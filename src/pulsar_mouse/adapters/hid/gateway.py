"""The HID gateway: implements the application's `MouseGateway` / `MouseSession` ports over a HID backend.

The backend is hidapi (`HidapiBackend`) or anything with the same `enumerate()` / `open()` shape (the
simulator's `SimulatedBus`). Discovery lists every dongle and cabled mouse of the model table on USB
interface 3 and asks each dongle which mouse is paired (01/84); a session opens one device afresh, asks who
is there, and talks to it under the process-wide lock.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

from ...domain.devices import DeviceInfo, FoundDevice, build_devices
from ...domain.errors import MouseAsleep, NoDongle, NotSupported
from ...domain.link import Link, identify
from ...domain.models import INTERFACE, MATCH_PIDS, VID, dongle_kind
from ...domain.settings import Battery, Settings
from ...domain.writes import Write
from . import registers
from .transport import Transport, lock

DEFAULT_TIMING: dict[str, float] = {"timeout": 3.0, "poll": 0.015, "write_gap": 0.03, "busy_retry_delay": 0.25}


class HidBackend(Protocol):
    """hidapi's shape: `enumerate()` lists HID interfaces as dicts, `open(path)` returns a `hid.device`-like handle."""

    def enumerate(self) -> list[dict[str, Any]]: ...

    def open(self, path: bytes) -> Any: ...


class HidapiBackend:
    """The real USB devices, through hidapi (`pip install hidapi`)."""

    timing = DEFAULT_TIMING

    def enumerate(self) -> list[dict[str, Any]]:
        try:
            import hid  # imported here so the rest works without it
        except ImportError as e:
            raise NoDongle(f"hid library missing: {e}") from e
        return hid.enumerate(VID, 0)

    def open(self, path: bytes):
        import hid

        dev = hid.device()
        dev.open_path(path)
        return dev


def may_open(entry: dict[str, Any]) -> bool:
    """The open rule: a Pulsar device interface of the model table (vendor 3710, a known PID, interface 3)."""
    return (
        entry.get("vendor_id", VID) == VID
        and entry.get("product_id") in MATCH_PIDS
        and entry.get("interface_number") == INTERFACE
    )


def _wrap(job, what: str):
    """Run `job`; an OSError from the HID layer (unplugged, refused) becomes NoDongle."""
    try:
        return job()
    except OSError as e:
        raise NoDongle(f"{what}: {e}") from e


class HidSession:
    """The `MouseSession` port over one open handle."""

    def __init__(self, transport: Transport):
        self.transport = transport

    @property
    def link(self) -> Link:
        return self.transport.link

    def read_settings(self, profile: int | None = None) -> Settings:
        return registers.read_settings(self.transport, profile)

    def read_battery(self) -> Battery:
        return registers.read_battery(self.transport)

    def read_firmware(self) -> bytes:
        return registers.read_firmware(self.transport)

    def read_led_color(self, profile: int, stage: int) -> tuple[int, int, int]:
        return registers.read_led_color(self.transport, profile, stage)

    def write(self, write: Write) -> None:
        self.transport.write(write.category, write.register, write.sub, write.profile, list(write.payload))

    def wait_busy(self) -> None:
        time.sleep(self.transport.busy_retry_delay)


class HidGateway:
    """The `MouseGateway` port over a HID backend."""

    def __init__(self, backend: HidBackend):
        self.backend = backend
        self.timing = {**DEFAULT_TIMING, **getattr(backend, "timing", {})}
        self._allowed: dict[bytes, int] = {}  # path -> USB PID of interfaces that passed the open rule

    def discover(self) -> list[DeviceInfo]:
        """Every Pulsar dongle and cabled mouse plugged in, identified, merged and in a stable order.

        Raises NoDongle when devices are there but none could be opened (or the hid library is missing).
        Sends only the 01/84 read (answered by the dongle itself) to each dongle.
        """
        with lock:
            entries = _wrap(self.backend.enumerate, "cannot list USB devices")
            seen: set[bytes] = set()
            found: list[FoundDevice] = []
            failures: list[str] = []
            for e in entries:
                pid, path = e.get("product_id"), e.get("path")
                if not may_open(e):
                    continue
                if path in seen:
                    continue
                seen.add(path)
                try:
                    link = identify(pid, pid) if dongle_kind(pid) is None else self._identify_dongle(path, pid)
                except NoDongle as err:
                    failures.append(str(err))
                    continue
                found.append(FoundDevice(path, link, e.get("serial_number") or "", e.get("product_string") or ""))
            if failures and not found:
                raise NoDongle(failures[0])
            self._allowed = {f.address: f.link.link_pid for f in found}
        return build_devices(found)

    def _identify_dongle(self, path: bytes, pid: int) -> Link:
        dev = _wrap(lambda: self.backend.open(path), f"cannot open the dongle 3710:{pid:04x}")
        try:
            t = Transport(dev, identify(pid, 0), **self.timing)
            try:
                return _wrap(lambda: registers.read_identity(t, pid), f"dongle 3710:{pid:04x} transfer failed")
            except MouseAsleep:
                return identify(pid, 0)  # the dongle did not answer: listed, as "no mouse"
        finally:
            dev.close()

    @contextmanager
    def session(self, device: DeviceInfo) -> Iterator[HidSession]:
        """Open the device, ask who is there (01/84), and hold the lock while the caller talks to it.

        Only an interface that passes the open rule (vendor 3710, a PID of the model table, interface 3) is opened:
        a `DeviceInfo` made by hand, or found by another gateway, is checked against a fresh listing first (which
        sends nothing). A device that is no longer listed raises NoDongle; one that is listed but cannot be opened
        raises NoDongle ("cannot open") from the open itself. The other dongles are never asked again.
        """
        if self._allowed.get(device.address) != device.link.link_pid:
            with lock:  # listing sends nothing: the open rule is checked on it, no dongle is asked anything
                entries = _wrap(self.backend.enumerate, "cannot list USB devices")
            entry = next((e for e in entries if e.get("path") == device.address), None)
            if entry is None:
                raise NoDongle(f"{device.name} is no longer connected")
            if not may_open(entry):
                raise NotSupported(
                    f"{device.name}: its interface does not pass the open rule (vendor 3710, a PID of the model table, "
                    "interface 3)"
                )
            if entry.get("product_id") != device.link.link_pid:
                raise NotSupported(
                    f"{device.name}: its interface is listed with PID {entry.get('product_id'):04X}, "
                    f"not {device.link.link_pid:04X}"
                )
            self._allowed[device.address] = device.link.link_pid  # it passes the open rule; opening may still fail
        with lock:
            dev = _wrap(lambda: self.backend.open(device.address), "cannot open the device")
            try:
                t = Transport(dev, device.link, **self.timing)
                try:
                    t.link = registers.read_identity(t, device.link.link_pid)
                    yield HidSession(t)
                except OSError as e:
                    raise NoDongle(f"device transfer failed: {e}") from e
            finally:
                dev.close()

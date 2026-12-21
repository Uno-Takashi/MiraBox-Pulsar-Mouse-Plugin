"""Connected devices: what one is, its stable id, how a saved id finds it again, the cable / dongle merge.

Device ids. Settings (a Stream Dock key, a script) refer to a device by a string that has to survive a
restart and a replug, and two identical dongles must get different ones. The id is
``<link PID>-<mouse PID>-<suffix>``, for example ``5402-3403-p1a2b3c4d5e``:

- the suffix is ``s<serial>`` when the USB device has a serial number of its own (stable everywhere,
  whichever port), else ``p<hash of the HID path>``. Pulsar's dongles report no serial number (checked on
  a 1K dongle), so in practice it is the path, which on Windows is stable for the same USB port. A serial
  that two connected devices share, or a placeholder such as ``000000``, is not trusted and the path is used.
- the link and mouse PIDs make the id readable and let `resolve()` find the device again when the path
  changed: a dongle moved to another port, or a mouse moved from its dongle to its cable.

A mouse on its cable switches its radio off, so its dongle (if plugged in too) answers every request with
"no radio link". When exactly one dongle reports the cabled mouse's PID, the two are merged into one device:
it is talked to over the cable, keeps the dongle's id (so a setting made while the mouse was wireless still
finds it) and takes the cable's id as an alias.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace

from .link import Link
from .models import MouseModel, dongle_kind


@dataclass(frozen=True)
class FoundDevice:
    """One interface found by a discovery adapter, identified, before ids are given."""

    address: bytes  # what the adapter opens (the HID path)
    link: Link
    serial: str = ""
    product: str = ""


@dataclass(frozen=True)
class DeviceInfo:
    """One connected device: a dongle (with the mouse paired to it) or a mouse on its cable."""

    id: str
    address: bytes  # opaque to the domain: what the adapter opens (the HID path of interface 3)
    link: Link
    serial: str = ""
    aliases: tuple[str, ...] = ()  # ids of devices merged into this one (the cable of a mouse whose dongle is in)
    product: str = ""  # the USB product string, e.g. "1K Dongle"

    @property
    def model(self) -> MouseModel | None:
        return self.link.model

    @property
    def wired(self) -> bool:
        return self.link.wired

    @property
    def name(self) -> str:
        """For people: "X2H V3 (1K dongle)", "Xlite V3 Wired (cable)", "no mouse paired (8K dongle)"."""
        model = self.link.model
        if model:
            what = model.short_name
        elif self.link.mouse_pid == 0:
            what = "no mouse paired"
        else:
            what = f"unknown mouse 0x{self.link.mouse_pid:04x}"
        return f"{what} ({self.link.connection})"

    def matches(self, device_id: str) -> bool:
        return device_id == self.id or device_id in self.aliases


_PLACEHOLDER_SERIAL = re.compile(r"^(.)\1*$")  # "0000", "FFFFFFFF": not a serial of its own


def usable_serial(serial: str | None) -> str:
    """The serial number cleaned to letters and digits, or "" when it is missing or a placeholder."""
    s = re.sub(r"[^0-9A-Za-z]", "", serial or "")[:32]
    return "" if not s or _PLACEHOLDER_SERIAL.match(s) else s


def make_device_id(link_pid: int, mouse_pid: int, address: bytes, serial: str = "") -> str:
    """The id of a device (see the module docstring). `serial` must already be one that may be trusted."""
    suffix = f"s{serial}" if serial else "p" + hashlib.sha1(bytes(address)).hexdigest()[:10]
    return f"{link_pid:04x}-{mouse_pid:04x}-{suffix}"


def parse_device_id(device_id: str) -> tuple[int, int, str] | None:
    """(link PID, mouse PID, suffix) of an id made by `make_device_id`, or None."""
    m = re.fullmatch(r"([0-9a-f]{4})-([0-9a-f]{4})-([sp][0-9A-Za-z]+)", device_id or "")
    return (int(m[1], 16), int(m[2], 16), m[3]) if m else None


def build_devices(found: list[FoundDevice]) -> list[DeviceInfo]:
    """Ids for every found interface, cabled mice merged with their dongle, in a stable order."""
    serial_count: dict[tuple[int, str], int] = {}
    for f in found:
        key = (f.link.link_pid, usable_serial(f.serial))
        serial_count[key] = serial_count.get(key, 0) + 1
    devices = []
    for f in found:
        serial = usable_serial(f.serial)
        trusted = serial if serial and serial_count[(f.link.link_pid, serial)] == 1 else ""
        devices.append(
            DeviceInfo(
                id=make_device_id(f.link.link_pid, f.link.mouse_pid, f.address, trusted),
                address=f.address,
                link=f.link,
                serial=f.serial,
                product=f.product,
            )
        )
    return sorted(merge_cables(devices), key=_order)


def merge_cables(devices: list[DeviceInfo]) -> list[DeviceInfo]:
    """A cabled mouse and the one dongle that reports it become one device (talked to over the cable)."""
    out = list(devices)
    for cable in [d for d in devices if d.wired]:
        cables = [d for d in devices if d.wired and d.link.mouse_pid == cable.link.mouse_pid]
        dongles = [d for d in devices if not d.wired and d.link.mouse_pid == cable.link.mouse_pid]
        if len(cables) != 1 or len(dongles) != 1:
            continue  # ambiguous (two such mice): list them apart
        dongle = dongles[0]
        out.remove(cable)
        out[out.index(dongle)] = replace(cable, id=dongle.id, aliases=(cable.id, *cable.aliases))
    return out


def _order(d: DeviceInfo) -> tuple:
    """Dongles first (5402, 5403, 5404), then cables; a merged mouse stands where its dongle does."""
    parsed = parse_device_id(d.id)
    link_pid = parsed[0] if parsed else d.link.link_pid
    return (0 if dongle_kind(link_pid) else 1, link_pid, d.id)


def resolve(devices: list[DeviceInfo], device_id: str) -> DeviceInfo | None:
    """The device a setting refers to: "" = the first one; else by id, then by the same USB device, then by mouse.

    1. a device with this id (or with it as an alias);
    2. the same dongle or cable (same USB PID and serial / path) now reporting another mouse, or none;
    3. the one device with the same mouse PID: the mouse moved between its dongle and its cable, or the
       dongle moved to another USB port. Two devices with that mouse match nothing (no guess).
    """
    if not device_id:
        return devices[0] if devices else None
    for d in devices:
        if d.matches(device_id):
            return d
    wanted = parse_device_id(device_id)
    if wanted is None:
        return None
    link_pid, mouse_pid, suffix = wanted
    for d in devices:
        for known in (d.id, *d.aliases):
            p = parse_device_id(known)
            if p and p[0] == link_pid and p[2] == suffix:
                return d
    if mouse_pid:
        same = [d for d in devices if d.link.mouse_pid == mouse_pid]
        if len(same) == 1:
            return same[0]
    return None


def numbered_names(devices: list[DeviceInfo]) -> list[str]:
    """Names for a menu; identical names get a number ("X2H V3 (1K dongle) #2")."""
    names = [d.name for d in devices]
    seen: dict[str, int] = {}
    out = []
    for name in names:
        if names.count(name) > 1:
            seen[name] = seen.get(name, 0) + 1
            name = f"{name} #{seen[name]}"
        out.append(name)
    return out

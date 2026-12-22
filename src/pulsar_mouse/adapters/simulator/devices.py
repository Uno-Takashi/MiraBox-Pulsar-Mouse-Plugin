"""Simulated USB devices behind hidapi's shape: dongles, cabled mice and a bus that holds several.

- `SimulatedDongle` / `SimulatedCable`: one USB device with HID interfaces 0..3; only interface 3 takes
  requests. A dongle answers 01/84 itself and relays the rest to its mouse ("no radio link" while the mouse
  sleeps or is on its cable). A 5403 dongle has the status LED.
- `SimulatedBus`: several devices, with hidapi's `enumerate()` / `open()` shape, so the HID gateway runs on it
  unchanged.
"""

from __future__ import annotations

import time
from itertools import count

from ...domain.models import VID, dongle_kind
from .mouse import SimulatedMouse

_paths = count(1)


class SimulatedDevice:
    """One USB device (a dongle or a cabled mouse) with HID interfaces 0..3; interface 3 takes requests."""

    def __init__(self, link_pid: int, mouse: SimulatedMouse | None, serial: str = "", product: str = ""):
        self.link_pid = link_pid
        self.mouse = mouse
        self.serial = serial
        self.product = product
        n = next(_paths)
        base = f"\\\\?\\HID#VID_{VID:04X}&PID_{link_pid:04X}&MI_0{{}}#sim&{n}#{{{{4d1e55b2}}}}"
        self.paths = {i: base.format(i).encode() for i in range(4)}
        self.sent: list[list[int]] = []  # every request frame, in order
        self.sent_at: list[float] = []
        self.writes: list[tuple[int, int, int, list[int]]] = []  # (category, register, profile, payload[:13])
        self.leds: dict[int, int] = {}  # 5403 status LED mode per profile
        self.waits = 0  # answer "waiting for the mouse" this many times before each answer
        self.drop = 0  # ignore this many requests (the reply register keeps the previous answer)
        self.opened = 0
        self.closed = 0
        self.opened_interfaces: list[int] = []  # the interface of every open, in order
        self._reply = [0] * 64
        self._pending = 0

    @property
    def is_dongle(self) -> bool:
        return dongle_kind(self.link_pid) is not None

    @property
    def path(self) -> bytes:
        return self.paths[3]

    def status_led(self, profile: int) -> int:
        if self.link_pid != 0x5403:
            raise OSError("only the 8K dongle 5403 has the status LED")
        return self.leds.get(profile, 1)

    def entries(self) -> list[dict]:
        return [
            {
                "path": path,
                "vendor_id": VID,
                "product_id": self.link_pid,
                "serial_number": self.serial,
                "manufacturer_string": "Pulsar",
                "product_string": self.product,
                "usage_page": 0xFFFF if i >= 2 else 0x0001,
                "usage": 1,
                "interface_number": i,
            }
            for i, path in self.paths.items()
        ]

    def writes_to(self, category: int, register: int) -> list[list[int]]:
        """The payloads written to one register, in order."""
        return [p for c, r, _, p in self.writes if (c, r) == (category, register)]

    def send_feature_report(self, data) -> int:
        if len(data) != 65 or data[0] != 0:
            raise OSError("expected a zero report ID and a 64-byte frame")
        f = list(data[1:])
        if f[62] | f[63] << 8 != sum(f[:62]) & 0xFFFF:
            raise OSError("bad checksum")
        self.sent.append(f)
        self.sent_at.append(time.perf_counter())  # a fine clock (monotonic ticks every ~15.6 ms on Windows)
        if self.drop:
            self.drop -= 1
            return len(data)
        r = [0] * 64
        r[1], r[2], r[3], r[6] = f[1], f[2], f[3], f[6]
        mouse = self.mouse
        if (f[1], f[2]) == (0x01, 0x84):  # answered by the dongle itself, even while the mouse sleeps
            pid = mouse.pid if mouse else 0
            r[0], r[6], r[7], r[8], r[9] = 0x01, VID & 0xFF, VID >> 8, pid & 0xFF, pid >> 8
            self._reply, self._pending = r, 0
            return len(data)
        if mouse is None or (self.is_dongle and (mouse.asleep or mouse.cabled)):
            r[0] = 0x05
            self._reply, self._pending = r, 0
            return len(data)
        r[0] = 0x01
        mouse.answer(self, f, r)
        self._reply = r
        self._pending = self.waits  # "waiting for the mouse" for a few polls first, like the radio round trip
        return len(data)

    def get_feature_report(self, report_id: int, length: int) -> list[int]:
        if (report_id, length) != (0, 65):
            raise OSError("expected report 0, 65 bytes")
        if self._pending:
            self._pending -= 1
            waiting = list(self._reply)
            waiting[0] = 0x02
            return [0] + waiting
        return [0] + self._reply


class SimulatedDongle(SimulatedDevice):
    """A dongle (5402 1K, 5403 8K with LED, 5404 8K) and the mouse paired with it (None = unpaired)."""

    def __init__(self, mouse: SimulatedMouse | None = None, link_pid: int = 0x5402, serial: str = ""):
        if dongle_kind(link_pid) is None:
            raise ValueError(f"{link_pid:#06x} is not a dongle PID")
        product = "1K Dongle" if link_pid == 0x5402 else "8K Dongle"
        super().__init__(link_pid, mouse, serial, product)


class SimulatedCable(SimulatedDevice):
    """A mouse on its own USB cable (the USB PID is the mouse's PID). Plugging it in turns its radio off."""

    def __init__(self, mouse: SimulatedMouse, serial: str = ""):
        super().__init__(mouse.pid, mouse, serial, "Pulsar mouse")
        mouse.cabled = True


class _Handle:
    """What `SimulatedBus.open()` returns: hidapi's `hid.device` calls, forwarded to one interface."""

    def __init__(self, device: SimulatedDevice, interface: int):
        self.device = device
        self.interface = interface
        self.closed = False
        device.opened += 1
        device.opened_interfaces.append(interface)

    def send_feature_report(self, data) -> int:
        if self.closed:
            raise OSError("handle closed")
        if self.interface != 3:
            raise OSError(f"interface {self.interface} does not take requests")
        return self.device.send_feature_report(data)

    def get_feature_report(self, report_id: int, length: int) -> list[int]:
        if self.closed:
            raise OSError("handle closed")
        return self.device.get_feature_report(report_id, length)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.device.closed += 1


class SimulatedBus:
    """Several simulated devices behind hidapi's `enumerate()` / `open()`; plug and unplug them at will."""

    timing = {"timeout": 0.5, "poll": 0.0005, "write_gap": 0.0, "busy_retry_delay": 0.0}

    def __init__(self, *devices: SimulatedDevice):
        self.devices = list(devices)

    @classmethod
    def single(cls, **mouse) -> SimulatedBus:
        """One 1K dongle with one mouse (keyword arguments go to SimulatedMouse)."""
        return cls(SimulatedDongle(SimulatedMouse(**mouse)))

    @property
    def dongle(self) -> SimulatedDevice:
        return self.devices[0]

    @property
    def mouse(self) -> SimulatedMouse | None:
        return self.devices[0].mouse

    def plug(self, device: SimulatedDevice) -> None:
        self.devices.append(device)
        if isinstance(device, SimulatedCable) and device.mouse:
            device.mouse.cabled = True

    def unplug(self, device: SimulatedDevice) -> None:
        self.devices.remove(device)
        if isinstance(device, SimulatedCable) and device.mouse:
            device.mouse.cabled = False

    def enumerate(self) -> list[dict]:
        return [e for d in self.devices for e in d.entries()]

    def open(self, path: bytes):
        for d in self.devices:
            for interface, p in d.paths.items():
                if p == path:
                    return _Handle(d, interface)
        raise OSError("device not connected")

    @property
    def sent(self) -> list[list[int]]:
        return [f for d in self.devices for f in d.sent]

    @property
    def writes(self) -> list[tuple[int, int, int, list[int]]]:
        return [w for d in self.devices for w in d.writes]

"""In-memory fakes of the application's ports: no HID, no simulator, just Settings objects."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace

from pulsar_mouse.domain.codecs import decode_lift_off
from pulsar_mouse.domain.devices import DeviceInfo
from pulsar_mouse.domain.errors import MouseAsleep, NoAnswer, NoDongle
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.settings import Battery, Settings
from pulsar_mouse.domain.writes import Write
from tests.factories import make_device, make_settings


class FakeDevice:
    """One device and the state of its mouse, changed by the writes the session gets."""

    def __init__(self, info: DeviceInfo | None = None, settings: Settings | None = None):
        self.info = info or make_device()
        self.settings = settings or make_settings(self.info.link)
        self.colors: dict[int, tuple[int, int, int]] = {1: self.settings.led_color}
        self.asleep = False  # every request answers "no radio link"
        self.no_answer = False  # reads time out
        self.busy_after_write = 0  # reads answer "no radio link" this many times after each write
        self.busy = 0
        self.answering: int | None = None  # another mouse PID answers the identity read
        self.ignore: set[tuple[int, int]] = set()  # writes answered but not taken
        self.writes: list[Write] = []
        self.waited = 0
        self.sessions = 0

    def apply(self, w: Write) -> None:
        s, pl, key = self.settings, w.payload, (w.category, w.register)
        if key == (0x05, 0x01):
            s = replace(s, active_step=pl[0], active_out_of_range=False)
        elif key == (0x02, 0x06):
            s = replace(s, active_profile=w.profile, profile=w.profile)
        elif key == (0x05, 0x04):
            n = pl[1]
            xs = tuple(pl[3 + i * 5] | pl[4 + i * 5] << 8 for i in range(n))
            ys = tuple(pl[5 + i * 5] | pl[6 + i * 5] << 8 for i in range(n))
            s = replace(s, active_step=pl[0], steps=xs, steps_y=ys)
        elif key == (0x01, 0x09):
            s = replace(s, polling_code=pl[0])
        elif key == (0x07, 0x02):
            raw = (pl[0], pl[1]) if s.link.lift_off_kind.value == "tenths" else (pl[1], 0)
            s = replace(s, lift_off_raw=raw, lift_off_tenths=decode_lift_off(*raw, s.link.lift_off_kind))
        elif key in ((0x07, 0x04), (0x07, 0x03), (0x07, 0x05)):
            s = replace(s, **{{0x04: "angle_snap", 0x03: "ripple", 0x05: "motion_sync"}[w.register]: bool(pl[0])})
        elif key == (0x04, 0x03):
            s = replace(s, debounce_ms=pl[0])
        elif key == (0x08, 0x05):
            s = replace(s, sleep_seconds=pl[0] | pl[1] << 8)
        elif key == (0x08, 0x08):
            s = replace(s, low_power=pl[0])
        elif key == (0x08, 0x09):
            s = replace(s, dongle_led=pl[0])
        elif key == (0x03, 0x04):
            s = replace(s, led_effect=pl[1], led_speed=pl[4])
        elif key == (0x03, 0x03):
            s = replace(s, led_brightness=pl[1])
        elif key == (0x05, 0x05):
            self.colors[pl[0]] = (pl[1], pl[2], pl[3])
            if pl[0] == 1:
                s = replace(s, led_color=(pl[1], pl[2], pl[3]))
        else:  # pragma: no cover - a test would have sent something the fake does not know
            raise AssertionError(f"unexpected write {w}")
        self.settings = s


class FakeSession:
    def __init__(self, device: FakeDevice):
        self.device = device

    @property
    def link(self) -> Link:
        d = self.device
        return Link(d.info.link.link_pid, d.answering if d.answering is not None else d.info.link.mouse_pid)

    def _check(self) -> None:
        if self.device.asleep:
            raise MouseAsleep("no radio link to the mouse")
        if self.device.no_answer:
            raise NoAnswer("the mouse did not answer")

    def read_settings(self, profile: int | None = None) -> Settings:
        self._check()
        if self.device.busy:
            self.device.busy -= 1
            raise MouseAsleep("busy")
        s = self.device.settings
        return replace(s, profile=profile or s.active_profile, link=self.link)

    def read_battery(self) -> Battery:
        self._check()
        return Battery(self.device.settings.battery, self.device.settings.charging)

    def read_firmware(self) -> bytes:
        self._check()
        return b"\x12\x10\x00\x00"

    def read_led_color(self, profile: int, stage: int) -> tuple[int, int, int]:
        self._check()
        return self.device.colors.get(stage, (255, 255, 255))

    def write(self, write: Write) -> None:
        self._check()
        self.device.writes.append(write)
        self.device.busy = self.device.busy_after_write
        if (write.category, write.register) not in self.device.ignore:
            self.device.apply(write)

    def wait_busy(self) -> None:
        self.device.waited += 1


class FakeGateway:
    """The MouseGateway port over FakeDevices."""

    def __init__(self, *devices: FakeDevice):
        self.devices = list(devices)
        self.fail: Exception | None = None  # raised by discover()
        self.discoveries = 0

    def discover(self) -> list[DeviceInfo]:
        self.discoveries += 1
        if self.fail:
            raise self.fail
        return [d.info for d in self.devices]

    @contextmanager
    def session(self, device: DeviceInfo):
        for d in self.devices:
            if d.info.id == device.id:
                d.sessions += 1
                yield FakeSession(d)
                return
        raise NoDongle("device not connected")

    @property
    def writes(self) -> list[Write]:
        return [w for d in self.devices for w in d.writes]


class FakeScheduler:
    def __init__(self):
        self.intervals = {}

    def set_interval(self, key, delay, callback):
        self.intervals[key] = (delay, callback)

    def clear_interval(self, key):
        self.intervals.pop(key, None)


class RecordingLog:
    def __init__(self):
        self.lines: list[tuple[str, str]] = []

    def info(self, message: str) -> None:
        self.lines.append(("info", message))

    def warning(self, message: str) -> None:
        self.lines.append(("warning", message))

    def error(self, message: str) -> None:
        self.lines.append(("error", message))

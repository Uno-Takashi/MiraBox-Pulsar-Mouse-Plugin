"""A simulated Pulsar mouse: its state, encoded the way its model does, and its answers to every register.

Per profile: DPI table, lift-off, LED effect / brightness / speed, stage colours. Global: polling rate, angle
snapping, ripple, motion sync, debounce, sleep timer, low-power threshold, battery. The model (from the PID)
decides the lift-off encoding and whether the battery registers exist. Any request the protocol does not
define, and any value the model would not take, raises OSError.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ...domain.codecs import encode_lift_off
from ...domain.models import ALL_POLLING_RATES, LiftOffKind, mouse_model

if TYPE_CHECKING:
    from .devices import SimulatedDevice


@dataclass
class SimulatedProfile:
    steps: list[tuple[int, int]]  # (X, Y) DPI per step
    active: int  # 1-based active step
    lod: tuple[int, int]  # the 07/82 answer bytes [7], [8]
    led_effect: int = 1
    led_brightness: int = 128
    led_speed: int = 0
    colors: dict[int, tuple[int, int, int]] = field(default_factory=dict)  # per DPI stage


class SimulatedMouse:
    """One mouse. Its model (from `pid`) decides the lift-off encoding and whether it has a battery."""

    def __init__(
        self,
        pid: int = 0x3403,
        battery: int = 64,
        charging: bool = False,
        profile: int = 1,
        profile_count: int = 6,
        steps: tuple[int, ...] = (400, 800, 1600, 3200),
        active: int = 2,
        lift_off: int = 10,  # tenths of a millimetre
        polling: int = 0x08,
        angle_snap: bool = False,
        ripple: bool = False,
        motion_sync: bool = False,
        debounce: int = 3,
        sleep_seconds: int = 60,
        low_power: int = 10,
        asleep: bool = False,
        cabled: bool = False,
        profile_at: int = 6,  # where 02/86 puts the active profile: [6] (X2H V3) or [7] (other firmware)
        firmware: tuple[int, int, int, int] = (0x12, 0x10, 0x00, 0x00),
    ):
        self.pid = pid
        model = mouse_model(pid)
        self.lift_off_kind = model.lift_off if model else LiftOffKind.TENTHS
        self.has_battery = model.has_battery if model else True
        self.battery, self.charging = battery, charging
        self.profile, self.profile_count = profile, profile_count
        lod = encode_lift_off(lift_off, self.lift_off_kind) or (0x02, 10)
        raw = lod if self.lift_off_kind is LiftOffKind.TENTHS else (lod[1], 0)
        self.profiles = {
            n: SimulatedProfile([(x, x) for x in steps], active, raw, colors={1: (255, 255, 255)})
            for n in range(1, profile_count + 1)
        }
        self.polling, self.angle_snap, self.ripple, self.motion_sync = polling, angle_snap, ripple, motion_sync
        self.debounce, self.sleep_seconds, self.low_power = debounce, sleep_seconds, low_power
        self.asleep, self.cabled = asleep, cabled
        self.profile_at = profile_at
        self.firmware = firmware
        self.ignore: set[tuple[int, int]] = set()  # writes (category, register) answered but not taken
        self.busy_after_write = 0  # answer "no radio link" this many times after each write (a busy mouse)
        self._busy = 0

    # Shortcuts to the active profile (what the tests and the old single-profile simulator used).
    @property
    def current(self) -> SimulatedProfile:
        return self.profiles[self.profile]

    @property
    def steps(self) -> list[int]:
        return [x for x, _ in self.current.steps]

    @steps.setter
    def steps(self, values) -> None:
        self.current.steps = [(x, x) for x in values]

    @property
    def active(self) -> int:
        return self.current.active

    @active.setter
    def active(self, step: int) -> None:
        self.current.active = step

    @property
    def lift_off(self) -> int | None:
        """The current profile's lift-off in tenths of a millimetre."""
        mode, value = self.current.lod
        if self.lift_off_kind is LiftOffKind.TENTHS:
            return value if mode == 2 else None
        return {0: 10, 1: 20}.get(mode)

    def _profile(self, n: int) -> SimulatedProfile:
        if n not in self.profiles:
            raise OSError(f"profile {n} does not exist")
        return self.profiles[n]

    def answer(self, device: SimulatedDevice, f: list[int], r: list[int]) -> None:
        """Fill the reply `r` to request `f`, or raise OSError for a request the protocol does not define."""
        category, register, profile = f[1], f[2] & 0x7F, f[6]
        if f[2] & 0x80:
            if self._busy:
                self._busy -= 1
                r[0] = 0x05
                return
            self._read(device, category, register, profile, f, r)
        else:
            self._write(device, category, register, profile, f)
            device.writes.append((category, register, profile, list(f[7:20])))
            self._busy = self.busy_after_write

    def _battery_only(self) -> None:
        if not self.has_battery:
            raise OSError("a wired-only model has no battery, sleep or low-power register")

    def _read(self, device, category, register, profile, f, r) -> None:
        key = (category, register)
        if key == (0x08, 0x01):
            self._battery_only()
            r[6] = self.battery
        elif key == (0x08, 0x03):
            self._battery_only()
            r[6] = 1 if self.charging else 0
        elif key == (0x02, 0x06):
            r[6], r[7] = 0, 0
            r[self.profile_at] = self.profile
        elif key == (0x02, 0x02) and f[3] == 0x10:
            r[6] = self.profile_count
            for i in range(1, self.profile_count + 1):
                r[6 + i] = i
        elif key == (0x01, 0x07):
            r[6:10] = list(self.firmware)
        elif key == (0x01, 0x09):
            r[7] = self.polling
        elif key == (0x05, 0x04):
            p = self._profile(profile)
            table = [p.active, len(p.steps)]
            for i, (x, y) in enumerate(p.steps):
                table += [i + 1, x & 0xFF, x >> 8, y & 0xFF, y >> 8]
            r[7 : 7 + len(table)] = table
        elif key == (0x05, 0x05):
            stage = f[7]
            r[7] = stage
            r[8:11] = list(self._profile(profile).colors.get(stage, (255, 255, 255)))
        elif key == (0x07, 0x02):
            r[7], r[8] = self._profile(profile).lod
        elif key == (0x07, 0x04):
            r[7] = int(self.angle_snap)
        elif key == (0x07, 0x03):
            r[7] = int(self.ripple)
        elif key == (0x07, 0x05):
            r[7] = int(self.motion_sync)
        elif key == (0x04, 0x03):
            r[7] = self.debounce
        elif key == (0x08, 0x05):
            self._battery_only()
            r[7], r[8] = self.sleep_seconds & 0xFF, self.sleep_seconds >> 8
        elif key == (0x08, 0x08):
            self._battery_only()
            r[7] = self.low_power
        elif key == (0x08, 0x09):
            r[7] = device.status_led(profile)
        elif key == (0x03, 0x03):
            r[7], r[8] = 0x01, self._profile(profile).led_brightness
        elif key == (0x03, 0x04):
            p = self._profile(profile)
            r[7], r[8], r[11] = 0x01, p.led_effect, p.led_speed
        else:
            raise OSError(f"unexpected read {category:02x}/{register | 0x80:02x}")

    def _write(self, device, category, register, profile, f) -> None:
        key = (category, register)
        payload = f[7:]
        take = key not in self.ignore
        if key == (0x01, 0x09):
            if payload[0] not in {code for _, code in ALL_POLLING_RATES}:
                raise OSError(f"polling code {payload[0]:#x} does not exist")
            if take:
                self.polling = payload[0]
        elif key == (0x02, 0x06):
            self._profile(profile)
            if take:
                self.profile = profile
        elif key == (0x05, 0x01):
            p = self._profile(profile)
            if not 1 <= payload[0] <= len(p.steps):
                raise OSError(f"step {payload[0]} out of range")
            if take:
                p.active = payload[0]
        elif key == (0x05, 0x04):
            p = self._profile(profile)
            if f[3] != 0x21:
                raise OSError("a DPI table write has sub 0x21")
            active, n = payload[0], payload[1]
            if not 1 <= n <= 6:
                raise OSError(f"bad step count {n}")
            steps = []
            for i in range(n):
                e = payload[2 + i * 5 : 7 + i * 5]
                if e[0] != i + 1:
                    raise OSError("DPI table entries are numbered from 1")
                steps.append((e[1] | e[2] << 8, e[3] | e[4] << 8))
            if take:
                p.steps, p.active = steps, active
        elif key == (0x05, 0x05):
            if not 1 <= payload[0] <= 6:
                raise OSError(f"stage {payload[0]} out of range")
            if take:
                self._profile(profile).colors[payload[0]] = (payload[1], payload[2], payload[3])
        elif key == (0x07, 0x02):
            pair = (payload[0], payload[1])
            choices = (7, 10, 20) if self.lift_off_kind is LiftOffKind.TENTHS else (10, 20)
            if pair not in {encode_lift_off(t, self.lift_off_kind) for t in choices}:
                raise OSError(f"lift-off bytes {pair} are not an encoding this model takes")
            if take:
                lod = pair if self.lift_off_kind is LiftOffKind.TENTHS else (pair[1], 0)
                self._profile(profile).lod = lod
        elif key in ((0x07, 0x04), (0x07, 0x03), (0x07, 0x05)):
            if payload[0] not in (0, 1):
                raise OSError("a switch takes 0 or 1")
            if take:
                name = {0x04: "angle_snap", 0x03: "ripple", 0x05: "motion_sync"}[register]
                setattr(self, name, bool(payload[0]))
        elif key == (0x04, 0x03):
            if payload[0] > 20:
                raise OSError("debounce over 20 ms")
            if take:
                self.debounce = payload[0]
        elif key == (0x08, 0x05):
            self._battery_only()
            if take:
                self.sleep_seconds = payload[0] | payload[1] << 8
        elif key == (0x08, 0x08):
            self._battery_only()
            if take:
                self.low_power = payload[0]
        elif key == (0x08, 0x09):
            device.status_led(profile)  # raises unless the dongle has the LED
            if take:
                device.leds[profile] = payload[0]
        elif key == (0x03, 0x04):
            if payload[0] != 0x01 or payload[1] > 2:
                raise OSError("bad LED effect block")
            if take:
                p = self._profile(profile)
                p.led_effect, p.led_speed = payload[1], payload[4]
        elif key == (0x03, 0x03):
            if payload[0] != 0x01:
                raise OSError("bad LED brightness frame")
            if take:
                self._profile(profile).led_brightness = payload[1]
        else:
            raise OSError(f"unexpected write {category:02x}/{register:02x}")

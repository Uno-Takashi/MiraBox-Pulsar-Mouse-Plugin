"""The typed reading of a mouse: `Settings` (everything) and `Battery` (the cheap part)."""

from __future__ import annotations

from dataclasses import dataclass

from .codecs import polling_hz
from .link import Link
from .models import MouseModel


@dataclass(frozen=True)
class Battery:
    percent: int | None  # None: a wired-only model (no battery)
    charging: bool = False


@dataclass(frozen=True)
class Settings:
    """Everything read from one mouse: the global registers and one profile (the active one by default)."""

    link: Link
    profile: int  # the profile the per-profile values below belong to
    active_profile: int  # the mouse's active profile (1-based)
    profile_count: int
    active_step: int  # 1-based active DPI step of `profile`, clamped into 1..len(steps)
    steps: tuple[int, ...]  # X DPI of each step
    steps_y: tuple[int, ...]  # Y DPI of each step (Fusion may store them apart)
    lift_off_tenths: int | None  # None: an answer in a layout not known (see codecs.decode_lift_off)
    lift_off_raw: tuple[int, int]  # bytes [7], [8] of the 07/82 answer, as they came
    polling_code: int  # the polling register code (0x08 = 1000 Hz)
    angle_snap: bool
    ripple: bool
    motion_sync: bool
    debounce_ms: int
    led_effect: int  # 0 off, 1 steady, 2 breathing (per profile)
    led_brightness: int  # 0-255
    led_speed: int  # breathing speed 0-100
    led_color: tuple[int, int, int]  # LED colour of DPI step 1 (RGB)
    active_out_of_range: bool = False  # the mouse's active step was outside 1..len(steps) (`active_step` is clamped)
    battery: int | None = None  # percent; None on a wired-only model
    charging: bool = False
    sleep_seconds: int | None = None  # None on a wired-only model
    low_power: int | None = None  # percent; None on a wired-only model
    dongle_led: int | None = None  # 1 connection status, 2 battery warning only; None = no status LED or no answer

    @property
    def model(self) -> MouseModel | None:
        return self.link.model

    @property
    def model_pid(self) -> int:
        return self.link.mouse_pid

    @property
    def dpi(self) -> int | None:
        """The DPI of the active step."""
        if 1 <= self.active_step <= len(self.steps):
            return self.steps[self.active_step - 1]
        return None

    @property
    def polling_hz(self) -> int | None:
        return polling_hz(self.polling_code)

    @property
    def lift_off_mm(self) -> float | None:
        return None if self.lift_off_tenths is None else self.lift_off_tenths / 10

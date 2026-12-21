"""`Mouse`: one device and every setting, the object the library hands out (`pulsar_mouse.open_device`)."""

from __future__ import annotations

from typing import Any

from ..domain.devices import DeviceInfo
from ..domain.link import Link
from ..domain.models import MouseModel
from ..domain.settings import Battery, Settings
from . import use_cases
from .ports import MouseGateway


class Mouse:
    """One device found by discovery: reads and writes, each in its own short session.

    Every setter checks the value against the model and the connection, skips the write when the mouse
    already has the value, writes, reads everything back, and raises VerifyFailed if the value did not stick.
    Setters return the `Settings` read back. Mice not in the model table are never written (NotSupported).
    """

    def __init__(self, info: DeviceInfo, gateway: MouseGateway):
        self.info = info
        self.gateway = gateway

    @property
    def id(self) -> str:
        return self.info.id

    @property
    def link(self) -> Link:
        return self.info.link

    @property
    def model(self) -> MouseModel | None:
        return self.info.model

    def _set(self, setting: str, value: Any, **options: Any) -> Settings:
        return use_cases.change_setting(self.gateway, self.info, setting, value, **options)

    # --- reading ---
    def read_settings(self, profile: int | None = None) -> Settings:
        """Everything: battery, the global registers, and `profile` (default: the active one)."""
        return use_cases.read_settings(self.gateway, self.info, profile)

    def read_battery(self) -> Battery:
        """Battery percent and charging only (two requests)."""
        return use_cases.read_battery(self.gateway, self.info)

    def read_firmware(self) -> bytes:
        """The four raw bytes of 01/87 (reported as the firmware; their meaning is not documented)."""
        return use_cases.read_firmware(self.gateway, self.info)

    def apply(self, setting: str, value: Any) -> Settings:
        """Set one setting by name ("step", "polling", "lod", ... see domain.writes.SETTINGS)."""
        return self._set(setting, value)

    # --- DPI and profiles ---
    def set_active_step(self, step: int, profile: int | None = None) -> Settings:
        """Make DPI step `step` (1-based) active, as the mouse's DPI button does (05/01/02)."""
        return self._set("step", step, profile=profile)

    def set_active_profile(self, profile: int) -> Settings:
        """Switch the mouse to `profile` (1..profile count)."""
        return self._set("profile", profile)

    def set_dpi(self, value: int, step: int | None = None, profile: int | None = None) -> Settings:
        """The DPI (X and Y) of one step (default: the active one), by writing the whole DPI table."""
        return self._set("dpi", value, step=step, profile=profile)

    def set_dpi_steps(self, values: list[int], active: int | None = None, profile: int | None = None) -> Settings:
        """Replace the DPI table: 1..6 steps and the active step (default: the current one, clamped)."""
        return self._set("dpi_steps", list(values), active=active, profile=profile)

    # --- sensor and timing ---
    def set_polling_rate(self, hz: int) -> Settings:
        """125, 250, 500 or 1000 Hz; 2000, 4000 and 8000 Hz too behind an 8K dongle."""
        return self._set("polling", hz)

    def set_lift_off(self, mm: float, profile: int | None = None) -> Settings:
        """Lift-off distance in mm: 0.7, 1 or 2 on the wireless models, 1 or 2 on the wired ones."""
        return self._set("lod", mm, profile=profile)

    def set_angle_snap(self, on: bool) -> Settings:
        return self._set("angle_snap", on)

    def set_ripple(self, on: bool) -> Settings:
        return self._set("ripple", on)

    def set_motion_sync(self, on: bool) -> Settings:
        return self._set("motion_sync", on)

    def set_debounce(self, ms: int) -> Settings:
        """Button debounce in ms: 0..15 (Fusion's range), 0..20 on the Xlite v4."""
        return self._set("debounce", ms)

    # --- power ---
    def set_sleep_timer(self, seconds: int) -> Settings:
        """Seconds of idle time before the mouse sleeps, 30..900 (mice with a battery only)."""
        return self._set("sleep", seconds)

    def set_low_power(self, percent: int) -> Settings:
        """Battery percent at which the mouse saves power, 0..100 (mice with a battery only)."""
        return self._set("low_power", percent)

    # --- lighting ---
    def set_led_effect(self, effect: int, speed: int | None = None, profile: int | None = None) -> Settings:
        """LED effect: 0 off, 1 steady, 2 breathing; `speed` 0..100 for breathing."""
        return self._set("led_effect", effect, speed=speed, profile=profile)

    def set_led_brightness(self, value: int, profile: int | None = None) -> Settings:
        """LED brightness 0..255."""
        return self._set("led_brightness", value, profile=profile)

    def set_led_color(self, rgb: tuple[int, int, int], profile: int | None = None) -> Settings:
        """The LED colour of every DPI step (the LED shows the active step's colour)."""
        return self._set("led_color", rgb, profile=profile)

    def set_dongle_led(self, mode: int) -> Settings:
        """The 8K dongle's status LED (5403 only): 1 connection status, 2 battery warning only."""
        return self._set("dongle_led", mode)

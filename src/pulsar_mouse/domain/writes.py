"""Planning a change: validate a value against the mouse and its connection, and say what to write and how to verify.

A plan is pure: given the `Link` (who is there), the `Settings` read just before, and the value asked for, it
returns the writes to send and a check of the settings read back, or None when the mouse already has the
value. Nothing here talks to a device; the application runs the plan through a session port.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .codecs import build_dpi_table, encode_lift_off, lift_off_verified
from .errors import InvalidValue, NotSupported
from .link import Link
from .models import (
    DONGLE_LED_MODES,
    LED_EFFECTS,
    LED_SPEED_MAX,
    LOW_POWER_MAX,
    MAX_PROFILES,
    MAX_STEPS,
    SLEEP_RANGE,
)
from .settings import Settings


@dataclass(frozen=True)
class Write:
    """One write request: category, register (bit 7 clear), sub, profile byte, payload from byte 7."""

    category: int
    register: int
    sub: int
    profile: int = 0
    payload: tuple[int, ...] = ()


@dataclass(frozen=True)
class WritePlan:
    what: str  # for messages: "polling rate 1000 Hz"
    writes: tuple[Write, ...]
    verify: Callable[[Settings], bool]  # whether the settings read back show the value


# The settings a change can name (what `plan` and the application's `change_setting` take).
SETTINGS = (
    "step",
    "profile",
    "dpi",
    "dpi_steps",
    "polling",
    "lod",
    "angle_snap",
    "ripple",
    "motion_sync",
    "debounce",
    "sleep",
    "low_power",
    "led_effect",
    "led_brightness",
    "led_color",
    "dongle_led",
)
SWITCHES = {"angle_snap": 0x04, "ripple": 0x03, "motion_sync": 0x05}  # register of each on / off setting
_SWITCH_NAMES = {"angle_snap": "angle snapping", "ripple": "ripple control", "motion_sync": "motion sync"}


def check_int(name: str, value: Any, low: int, high: int) -> int:
    """`value` if it is an int (not a bool) in low..high, else InvalidValue."""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise InvalidValue(f"{name} {value!r} out of {low}..{high}")
    return value


def check_color(rgb: Any) -> tuple[int, int, int]:
    try:
        rgb = tuple(rgb)
    except TypeError:
        raise InvalidValue(f"colour {rgb!r}: three values (R, G, B) expected") from None
    if len(rgb) != 3:
        raise InvalidValue(f"colour {rgb!r}: three values (R, G, B) expected")
    for c in rgb:
        check_int("colour component", c, 0, 255)
    return rgb  # type: ignore[return-value]


def check_static(setting: str, value: Any, profile: int | None = None, speed: int | None = None) -> None:
    """What can be checked without the mouse (ranges that do not depend on the model or the connection)."""
    if setting not in SETTINGS:
        raise InvalidValue(f"unknown setting {setting!r}")
    if profile is not None:
        check_int("profile", profile, 1, MAX_PROFILES)
    if setting == "profile":
        check_int("profile", value, 1, MAX_PROFILES)
    elif setting in SWITCHES and not isinstance(value, bool):
        raise InvalidValue(f"{_SWITCH_NAMES[setting]} must be True or False")
    elif setting == "lod" and (isinstance(value, bool) or not isinstance(value, int | float)):
        raise InvalidValue(f"lift-off {value!r} is not a distance in mm")
    elif setting == "dpi_steps" and not 1 <= len(list(value)) <= MAX_STEPS:
        raise InvalidValue(f"{len(list(value))} DPI steps: 1..{MAX_STEPS} are possible")
    elif setting == "led_effect":
        check_int("LED effect", value, min(LED_EFFECTS), max(LED_EFFECTS))
        if speed is not None:
            check_int("LED speed", speed, 0, LED_SPEED_MAX)
    elif setting == "led_brightness":
        check_int("LED brightness", value, 0, 255)
    elif setting == "led_color":
        check_color(value)
    elif setting == "dongle_led":
        check_int("dongle LED mode", value, min(DONGLE_LED_MODES), max(DONGLE_LED_MODES))


def _plan(what: str, verify: Callable[[Settings], bool], *writes: Write) -> WritePlan:
    return WritePlan(what, writes, verify)


# --- DPI and profiles ---


def plan_active_step(link: Link, s: Settings, step: int) -> WritePlan | None:
    """Make DPI step `step` (1-based) active, as the mouse's DPI button does (05/01/02)."""
    check_int("DPI step", step, 1, len(s.steps))
    if step == s.active_step and not s.active_out_of_range:
        return None
    return _plan(
        f"DPI step {step}",
        lambda a: a.active_step == step and not a.active_out_of_range,
        Write(0x05, 0x01, 0x02, s.profile, (step,)),
    )


def plan_active_profile(link: Link, s: Settings, profile: int) -> WritePlan | None:
    """Switch to `profile` (02/06/01, the profile in the profile byte, no payload)."""
    check_int("profile", profile, 1, s.profile_count)
    if s.active_profile == profile:
        return None
    return _plan(f"profile {profile}", lambda a: a.active_profile == profile, Write(0x02, 0x06, 0x01, profile))


def check_dpi(link: Link, value: Any, keep: tuple[int, ...] = ()) -> None:
    """A new DPI value is in the model's range and on its grid; values already on the mouse may stay as they are."""
    if value in keep and isinstance(value, int) and not isinstance(value, bool):
        return  # already on the mouse (Fusion may store values off the grid): written back as it is
    check_int("DPI", value, link.dpi_min, link.dpi_max)
    if value % link.dpi_step:
        raise InvalidValue(f"DPI {value} is not a multiple of {link.dpi_step}")


def plan_dpi(link: Link, s: Settings, value: int, step: int | None = None) -> WritePlan | None:
    """The DPI (X and Y) of one step (default: the active one), by writing the whole table (05/04/21)."""
    n = step or s.active_step
    check_int("DPI step", n, 1, len(s.steps))
    check_dpi(link, value)
    if s.steps[n - 1] == value and s.steps_y[n - 1] == value and not s.active_out_of_range:
        return None
    xs, ys = list(s.steps), list(s.steps_y)
    xs[n - 1] = ys[n - 1] = value
    writes = [Write(0x05, 0x04, 0x21, s.profile, tuple(build_dpi_table(s.active_step, xs, ys)))]
    if s.active_out_of_range:  # the table's active byte is not always taken: set it on its own
        writes.append(Write(0x05, 0x01, 0x02, s.profile, (s.active_step,)))
    return _plan(
        f"{value} DPI",
        lambda a: a.steps[n - 1 : n] == (value,) and a.steps_y[n - 1 : n] == (value,) and not a.active_out_of_range,
        *writes,
    )


def plan_dpi_steps(link: Link, s: Settings, values: list[int], active: int | None = None) -> WritePlan | None:
    """Replace the DPI table: 1..6 steps (X = Y for new values) and the active step (default: the current one).

    A step whose value stays where it was keeps its Y DPI. Values already on the mouse may stay off the grid.
    """
    values = list(values)
    if not 1 <= len(values) <= MAX_STEPS:
        raise InvalidValue(f"{len(values)} DPI steps: 1..{MAX_STEPS} are possible")
    for v in values:
        check_dpi(link, v, keep=s.steps)
    want = active if active is not None else min(max(s.active_step, 1), len(values))
    check_int("active step", want, 1, len(values))
    ys = [s.steps_y[i] if i < len(s.steps) and s.steps[i] == v else v for i, v in enumerate(values)]
    if tuple(values) == s.steps and tuple(ys) == s.steps_y and want == s.active_step and not s.active_out_of_range:
        return None
    return _plan(
        f"DPI steps {values}",
        lambda a: (
            a.steps == tuple(values) and a.steps_y == tuple(ys) and a.active_step == want and not a.active_out_of_range
        ),
        Write(0x05, 0x04, 0x21, s.profile, tuple(build_dpi_table(want, values, ys))),
        # The table's active byte is not always taken (seen on a profile that is not the active one).
        Write(0x05, 0x01, 0x02, s.profile, (want,)),
    )


# --- sensor and timing ---


def plan_polling(link: Link, s: Settings, hz: int) -> WritePlan | None:
    """125, 250, 500 or 1000 Hz; 2000, 4000 and 8000 Hz too behind an 8K dongle (01/09/02)."""
    code = dict(link.polling_rates).get(hz)
    if code is None:
        raise InvalidValue(f"{hz} Hz is not offered on the {link.connection}: {link.polling_hz_choices}")
    if s.polling_code == code:
        return None
    return _plan(f"polling rate {hz} Hz", lambda a: a.polling_code == code, Write(0x01, 0x09, 0x02, 0, (code,)))


def plan_lift_off(link: Link, s: Settings, mm: float) -> WritePlan | None:
    """Lift-off distance in mm: 0.7, 1 or 2 on the wireless models, 1 or 2 on the wired ones (07/02/03)."""
    tenths = round(mm * 10)
    kind = link.lift_off_kind
    encoded = encode_lift_off(tenths, kind)
    if encoded is None or abs(mm * 10 - tenths) > 1e-6:
        choices = [c / 10 for c in link.model.lift_off_choices] if link.model else []
        raise InvalidValue(f"lift-off {mm} mm is not one this mouse takes: {choices}")
    if lift_off_verified(s.lift_off_raw, tenths, kind):
        return None
    return _plan(
        f"lift-off {mm} mm",
        lambda a: lift_off_verified(a.lift_off_raw, tenths, kind),
        Write(0x07, 0x02, 0x03, s.profile, encoded),
    )


def plan_switch(link: Link, s: Settings, setting: str, on: bool) -> WritePlan | None:
    """Angle snapping (07/04/02), ripple control (07/03/02) or motion sync (07/05/02) on or off."""
    if not isinstance(on, bool):
        raise InvalidValue(f"{_SWITCH_NAMES[setting]} must be True or False")
    if getattr(s, setting) == on:
        return None
    return _plan(
        f"{_SWITCH_NAMES[setting]} {'on' if on else 'off'}",
        lambda a: getattr(a, setting) == on,
        Write(0x07, SWITCHES[setting], 0x02, 0, (1 if on else 0,)),
    )


def plan_debounce(link: Link, s: Settings, ms: int) -> WritePlan | None:
    """Button debounce in ms: 0..15 (Fusion's range), 0..20 on the Xlite v4 (04/03/03)."""
    check_int("debounce (ms)", ms, 0, link.model.debounce_max if link.model else 15)
    if s.debounce_ms == ms:
        return None
    return _plan(f"debounce {ms} ms", lambda a: a.debounce_ms == ms, Write(0x04, 0x03, 0x03, 0, (ms,)))


# --- power ---


def _battery_only(link: Link, what: str) -> None:
    if not link.has_battery:  # only a known wired model has no battery (an unknown mouse counts as having one)
        raise NotSupported(f"{link.model.short_name} has no battery: no {what}")


def plan_sleep(link: Link, s: Settings, seconds: int) -> WritePlan | None:
    """Seconds of idle time before the mouse sleeps, 30..900 (08/05/03; mice with a battery only)."""
    _battery_only(link, "sleep timer")
    check_int("sleep timer (s)", seconds, *SLEEP_RANGE)
    if s.sleep_seconds == seconds:
        return None
    return _plan(
        f"sleep timer {seconds} s",
        lambda a: a.sleep_seconds == seconds,
        Write(0x08, 0x05, 0x03, 0, (seconds & 0xFF, seconds >> 8)),
    )


def plan_low_power(link: Link, s: Settings, percent: int) -> WritePlan | None:
    """Battery percent at which the mouse saves power, 0..100 (08/08/02; mice with a battery only)."""
    _battery_only(link, "low-power threshold")
    check_int("low-power threshold (%)", percent, 0, LOW_POWER_MAX)
    if s.low_power == percent:
        return None
    return _plan(
        f"low-power threshold {percent} %", lambda a: a.low_power == percent, Write(0x08, 0x08, 0x02, 0, (percent,))
    )


# --- lighting ---


def plan_led_effect(link: Link, s: Settings, effect: int, speed: int | None = None) -> WritePlan | None:
    """LED effect: 0 off, 1 steady, 2 breathing; `speed` 0..100 for breathing (03/04/0F).

    Breathing with speed 0 would not breathe, so it gets speed 50 unless one is given; an effect other than
    off on a brightness of 0 would stay dark, so the brightness is set to 128 then.
    """
    check_int("LED effect", effect, min(LED_EFFECTS), max(LED_EFFECTS))
    if speed is not None:
        check_int("LED speed", speed, 0, LED_SPEED_MAX)
    sp = speed if speed is not None else (50 if effect == 2 and s.led_speed == 0 else s.led_speed)
    if s.led_effect == effect and s.led_speed == sp:
        return None
    writes = [Write(0x03, 0x04, 0x0F, s.profile, (0x01, effect, 0x00, 0x00, sp))]
    if effect != 0 and s.led_brightness == 0:
        writes.append(Write(0x03, 0x03, 0x03, s.profile, (0x01, 128)))
    return _plan(
        f"LED effect {LED_EFFECTS[effect]}",
        lambda a: a.led_effect == effect and (speed is None or a.led_speed == speed),
        *writes,
    )


def plan_led_brightness(link: Link, s: Settings, value: int) -> WritePlan | None:
    """LED brightness 0..255 (03/03/03)."""
    check_int("LED brightness", value, 0, 255)
    if s.led_brightness == value:
        return None
    return _plan(
        f"LED brightness {value}",
        lambda a: a.led_brightness == value,
        Write(0x03, 0x03, 0x03, s.profile, (0x01, value)),
    )


def led_color_write(s: Settings, stage: int, rgb: tuple[int, int, int]) -> Write:
    """The colour of one DPI stage (05/05/05 [stage, R, G, B]). Every stage is painted (see the application)."""
    return Write(0x05, 0x05, 0x05, s.profile, (stage, *rgb))


def plan_dongle_led(link: Link, s: Settings, mode: int) -> WritePlan | None:
    """The 8K dongle's status LED (5403 only): 1 connection status, 2 battery warning only (08/09/02)."""
    check_int("dongle LED mode", mode, min(DONGLE_LED_MODES), max(DONGLE_LED_MODES))
    if not link.has_status_led:
        raise NotSupported(f"the {link.connection} has no status LED (only the 8K dongle 3710:5403)")
    if s.dongle_led == mode:
        return None
    return _plan(
        f"dongle LED mode {mode}",
        lambda a: a.dongle_led == mode,
        Write(0x08, 0x09, 0x02, s.active_profile, (mode,)),  # under the mouse's active profile, as it is read
    )


def plan(
    setting: str,
    link: Link,
    s: Settings,
    value: Any,
    step: int | None = None,
    active: int | None = None,
    speed: int | None = None,
) -> WritePlan | None:
    """The plan for any setting by name (all but "led_color", which paints stage by stage)."""
    if setting == "step":
        return plan_active_step(link, s, value)
    if setting == "profile":
        return plan_active_profile(link, s, value)
    if setting == "dpi":
        return plan_dpi(link, s, value, step)
    if setting == "dpi_steps":
        return plan_dpi_steps(link, s, value, active)
    if setting == "polling":
        return plan_polling(link, s, value)
    if setting == "lod":
        return plan_lift_off(link, s, value)
    if setting in SWITCHES:
        return plan_switch(link, s, setting, value)
    if setting == "debounce":
        return plan_debounce(link, s, value)
    if setting == "sleep":
        return plan_sleep(link, s, value)
    if setting == "low_power":
        return plan_low_power(link, s, value)
    if setting == "led_effect":
        return plan_led_effect(link, s, value, speed)
    if setting == "led_brightness":
        return plan_led_brightness(link, s, value)
    if setting == "dongle_led":
        return plan_dongle_led(link, s, value)
    raise InvalidValue(f"unknown setting {setting!r}")

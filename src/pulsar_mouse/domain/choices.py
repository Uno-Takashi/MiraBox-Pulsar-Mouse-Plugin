"""The values a control steps through: what a knob turns or a key cycles, per mouse and connection."""

from __future__ import annotations

from typing import Any

from .models import LOW_POWER_CHOICES, SLEEP_CHOICES
from .settings import Settings

# Settings a knob turns or a key cycles through, and settings a key toggles (names of writes.SETTINGS).
STEPPED = ("step", "profile", "polling", "lod", "debounce", "sleep", "low_power")
TOGGLES = ("motion_sync", "angle_snap", "ripple")


def current_value(s: Settings, kind: str) -> Any:
    """The value of one setting as the mouse has it (None when it has none: no battery, unknown code)."""
    return {
        "step": s.active_step,
        "profile": s.active_profile,
        "polling": s.polling_hz,
        "lod": s.lift_off_mm,
        "debounce": s.debounce_ms,
        "sleep": s.sleep_seconds,
        "low_power": s.low_power,
        "motion_sync": s.motion_sync,
        "angle_snap": s.angle_snap,
        "ripple": s.ripple,
    }[kind]


def choices_for(s: Settings, kind: str) -> tuple:
    """The values a control steps through on this mouse and connection (empty: not available here)."""
    link, model = s.link, s.link.model
    if kind == "step":
        return tuple(range(1, len(s.steps) + 1))
    if kind == "profile":
        return tuple(range(1, s.profile_count + 1))
    if kind == "polling":
        return link.polling_hz_choices
    if kind == "lod":
        return tuple(t / 10 for t in model.lift_off_choices) if model else ()
    if kind == "debounce":
        return model.debounce_choices if model else ()
    if kind == "sleep":
        return SLEEP_CHOICES if link.has_battery else ()
    if kind == "low_power":
        return LOW_POWER_CHOICES if link.has_battery else ()
    if kind in TOGGLES:
        return (False, True)
    raise KeyError(kind)


def step_value(choices: tuple, current: Any, delta: int, wrap: bool) -> Any:
    """The choice `delta` places from `current` (clamped at the ends, or wrapping around).

    A current value that is not one of the choices (8000 Hz set behind an 8K dongle, now on a cable) counts
    as sitting between its neighbours; without wrapping, a step past the last choice keeps it.
    """
    if not choices or delta == 0:
        return None
    n = len(choices)
    if current in choices:
        index = choices.index(current) + delta
    elif current is None:
        index = 0 if delta > 0 else n - 1
    else:
        below = sum(1 for c in choices if c < current)  # how many choices are under it
        index = below + delta - 1 if delta > 0 else below + delta
        if not wrap and ((delta > 0 and below == n) or (delta < 0 and below == 0)):
            return current  # nothing further that way
    return choices[index % n] if wrap else choices[max(0, min(n - 1, index))]

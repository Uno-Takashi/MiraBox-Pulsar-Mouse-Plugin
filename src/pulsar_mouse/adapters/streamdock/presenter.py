"""The presenter: turns the application's `View` into a plain `Picture` view model, and that into an image URL.

What a knob or key shows for each control: the value as text, its unit, a caption naming the setting, and
the dots (one per choice, the current one filled).
"""

from __future__ import annotations

from collections.abc import Callable

from PIL import Image

from ...application.monitor import View
from ...domain.choices import TOGGLES
from ..render import Picture, data_url

# control name (a knob's `control`, or what a key shows) -> the setting it shows
KINDS = {
    "dpi": "step",
    "polling": "polling",
    "lod": "lod",
    "profile": "profile",
    "debounce": "debounce",
    "sleep": "sleep",
    "low_power": "low_power",
    "motion_sync": "motion_sync",
    "angle_snap": "angle_snap",
    "ripple": "ripple",
}
CAPTIONS = {
    "dpi": "",
    "polling": "POLLING",
    "lod": "LIFT-OFF",
    "profile": "PROFILE",
    "debounce": "DEBOUNCE",
    "sleep": "SLEEP",
    "low_power": "LOW POWER",
    "motion_sync": "MOTION SYNC",
    "angle_snap": "ANGLE SNAP",
    "ripple": "RIPPLE",
}
UNITS = {"polling": "Hz", "lod": "mm", "debounce": "ms", "sleep": "min", "low_power": "%"}
LABELS = ("model", "mouse")  # settings.label: the mouse model ("X2H V3") or the word "Mouse"
DEFAULT_LABEL = "model"


def label_text(view: View, setting: str | None) -> str:
    if (setting or DEFAULT_LABEL) == "model" and view.model:
        return view.model.short_name
    return "Mouse"


def _sleep_text(seconds: int) -> tuple[str, str]:
    if seconds < 60:
        return str(seconds), "s"
    if seconds % 60 == 0:
        return str(seconds // 60), "min"
    return f"{seconds / 60:.1f}", "min"


def picture(view: View, control: str, label: str | None = None) -> Picture:
    """The picture's content for `control` (one of KINDS) on this view, with the `label` setting."""
    base = {"label": label_text(view, label), "percent": view.percent, "charging": view.charging}
    if control == "dpi":
        dpi = view.dpi
        return Picture(
            value=None if dpi is None else str(dpi), unit="DPI", active=view.active, count=len(view.steps), **base
        )
    kind, caption = KINDS[control], CAPTIONS[control]
    value = view.value(kind)
    if kind in TOGGLES:
        return Picture(value=None if value is None else ("ON" if value else "OFF"), caption=caption, **base)
    choices = view.choices(kind)
    if view.settings is not None and not choices:
        return Picture(value="N/A", caption=caption, **base)  # not on this mouse (a sleep timer without a battery)
    dots = {"active": choices.index(value) + 1 if value in choices else None, "count": len(choices)}
    if value is None:
        return Picture(value=None, unit=UNITS.get(kind, ""), caption=caption, **dots, **base)
    if kind == "lod":
        text, unit = f"{value:.1f}", "mm"
    elif kind == "profile":
        text, unit = str(value), f"of {view.settings.profile_count}"
    elif kind == "sleep":
        text, unit = _sleep_text(value)
    else:
        text, unit = str(value), UNITS[kind]
    return Picture(value=text, unit=unit, caption=caption, **dots, **base)


def image_url(draw: Callable[[Picture], Image.Image], view: View, control: str, label: str | None = None) -> str:
    """The data: URL of the picture for `control`, drawn by `draw` (the knob's or the key's)."""
    return data_url(draw(picture(view, control, label)))

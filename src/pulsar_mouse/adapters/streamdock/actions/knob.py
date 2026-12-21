"""The knob: one setting of the mouse in the control bar, with the battery; turn to change it, press to read again.

UUID: com.unotakashi.pulsarmouse.knob
settings: {"control": "dpi" | "polling" | "lod" | "profile" | "debounce" | "sleep" | "low_power",
           "device": "" | a device id, "label": "model" | "mouse"}

Turning right goes to the next value of the setting and left to the previous one, stopping at the first and
the last (a knob does not jump from the last value back to the first). "dpi" moves through the DPI steps of
the active profile, "polling" through the polling rates of the connection, "lod" through the lift-off
distances of the model, "profile" through the profiles, "debounce", "sleep" and "low_power" through the
values Fusion offers.
"""

from __future__ import annotations

from ...render import draw_knob
from ..presenter import KINDS
from .base import MouseAction

CONTROLS = ("dpi", "polling", "lod", "profile", "debounce", "sleep", "low_power")
DEFAULT_CONTROL = "dpi"


class KnobAction(MouseAction):
    draw = staticmethod(draw_knob)

    def shown(self) -> str:
        control = self.settings.get("control")
        return control if control in CONTROLS else DEFAULT_CONTROL

    def on_dial_rotate(self, payload: dict) -> None:
        ticks = int(payload.get("ticks") or 0)
        if ticks:
            self.move(KINDS[self.shown()], ticks, wrap=False)

    def on_dial_up(self, payload: dict) -> None:  # pressed and released
        self.monitor.refresh()

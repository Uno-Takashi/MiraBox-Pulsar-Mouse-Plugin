"""The key: one setting of the mouse on a key face, with the battery; press to change it (or just to read again).

UUID: com.unotakashi.pulsarmouse.key
settings: {"press": "next" | "previous" | "refresh" | "polling" | "lod" | "profile"
                    | "motion_sync" | "angle_snap" | "ripple",
           "device": "" | a device id, "label": "model" | "mouse"}

"next" and "previous" step the DPI and wrap around like the mouse's own DPI button; put two keys side by
side (one "next", one "previous") to get an up / down pair. "refresh" shows the DPI and only reads again.
"polling", "lod" and "profile" go to the next value and wrap around; "motion_sync", "angle_snap" and
"ripple" switch the setting on or off. The key shows the value it controls.
"""

from __future__ import annotations

from ...render import draw_key
from ..presenter import KINDS
from .base import MouseAction

PRESS = ("next", "previous", "refresh", "polling", "lod", "profile", "motion_sync", "angle_snap", "ripple")
DEFAULT_PRESS = "next"
CYCLES = ("polling", "lod", "profile")
TOGGLES = ("motion_sync", "angle_snap", "ripple")


class KeyAction(MouseAction):
    draw = staticmethod(draw_key)

    def press(self, settings: dict | None = None) -> str:
        press = (settings or self.settings).get("press")
        return press if press in PRESS else DEFAULT_PRESS

    def shown(self) -> str:
        press = self.press()
        return press if press in CYCLES or press in TOGGLES else "dpi"

    def on_key_up(self, payload: dict) -> None:
        press = self.press(payload.get("settings"))
        if press == "next":
            self.move("step", +1, wrap=True)
        elif press == "previous":
            self.move("step", -1, wrap=True)
        elif press in CYCLES:
            self.move(KINDS[press], +1, wrap=True)
        elif press in TOGGLES:
            self.toggle(KINDS[press])
        else:
            self.monitor.refresh()

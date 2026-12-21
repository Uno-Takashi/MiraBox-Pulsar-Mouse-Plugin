"""What the knob and the key share: following a device's monitor, presenting its view, the device list."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PIL import Image

from ....application.monitor import MonitorRegistry, MouseMonitor, View
from ....application.use_cases import DeviceSummary
from ...render import Picture
from ..presenter import image_url
from ..runtime.action import Action


class MouseAction(Action):
    """A controller for one placed action: Stream Dock events in, monitor calls out, pictures back.

    settings: {"device": "" (the first device found) | a device id, "label": "model" | "mouse", ...}
    Subclasses choose the picture (`draw`) and what it shows (`shown`).
    """

    draw: Callable[[Picture], Image.Image]

    def __init__(self, action: str, context: str, settings: dict, plugin, registry: MonitorRegistry):
        super().__init__(action, context, settings, plugin)
        self.registry = registry
        self.monitor: MouseMonitor = registry.monitor(self.device_setting)
        self._image: str | None = None
        self._view = View()
        self._show_lock = threading.Lock()  # views arrive on the monitor's poller and writer threads

    @property
    def device_setting(self) -> str:
        return str(self.settings.get("device") or "")

    def shown(self) -> str:
        """The control whose value the picture shows (see presenter.KINDS)."""
        return "dpi"

    def _follow(self, monitor: MouseMonitor) -> None:
        self.monitor = monitor
        monitor.subscribe(self.context, lambda view: self._from(monitor, view), self.plugin.timer)

    def _from(self, monitor: MouseMonitor, view: View) -> None:
        if monitor is self.monitor:  # a late view of a device this action no longer shows is dropped
            self.show(view)

    def on_appeared(self) -> None:
        self.set_title("")  # the picture carries everything
        self._follow(self.monitor)

    def on_will_disappear(self) -> None:
        self.monitor.unsubscribe(self.context)

    def on_delete_action(self, data: dict) -> None:
        self.monitor.unsubscribe(self.context)

    def on_did_receive_settings(self, settings: dict) -> None:
        old = self.device_setting
        super().on_did_receive_settings(settings)
        if self.device_setting != old:
            self.monitor.unsubscribe(self.context)
            self._view = View()
            self._follow(self.registry.monitor(self.device_setting))
        else:
            self.show(self._view)

    def on_send_to_plugin(self, payload: dict) -> None:
        """The property inspector's requests: {"request": "listDevices"} -> {"devices": [{id, name, aliases}]}."""
        if payload.get("request") == "listDevices":
            self.registry.list_devices(self._send_devices)

    def _send_devices(self, devices: list[DeviceSummary]) -> None:
        listed = [{"id": d.id, "name": d.name, "aliases": list(d.aliases)} for d in devices]
        self.send_to_property_inspector({"devices": listed})

    def show(self, view: View) -> None:
        """Draw and send the picture, one at a time, always from the latest view of the followed monitor (a view
        handed in by a slower thread may already be older)."""
        with self._show_lock:
            view = self.monitor.view()
            self._view = view
            url = image_url(type(self).draw, view, self.shown(), self.settings.get("label"))
            if url != self._image:  # only send what changed
                self.set_image(url)
                self._image = url

    def _result(self, ok: bool) -> None:
        if not ok:
            self.show_alert()

    def move(self, kind: str, delta: int, wrap: bool) -> None:
        """Step a setting; ⚠ on this action when it cannot be done or the mouse refused it."""
        if not self.monitor.move(kind, delta, wrap=wrap, on_result=self._result):
            self.show_alert()

    def toggle(self, kind: str) -> None:
        if not self.monitor.toggle(kind, on_result=self._result):
            self.show_alert()

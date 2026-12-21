"""The shared monitor: one view of each device for every key and knob, polling and serialised changes.

A `MouseMonitor` follows one device setting ("" = the first device found, or a device id): it reads the
device every `poll_interval` seconds while at least one subscriber shows it, hands each subscriber the latest
`View`, and serialises changes: a burst of requests (a fast knob spin) is shown at once and written as one
write of the last value, per setting. The `MonitorRegistry` keeps one monitor per device setting, and passes
a fresh reading on to the other monitors that show the same device (a knob on "" and a key on that device's
id stay in step without a second poll). A poll that began before a change was asked for or written is dropped,
and a subscriber that raises is logged and skipped: it never stops the polling or the writer. Everything goes
through the ports: the gateway, the scheduler, the task runner and the log.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from ..domain.choices import choices_for, current_value, step_value
from ..domain.devices import DeviceInfo
from ..domain.errors import MouseAsleep
from ..domain.models import MouseModel
from ..domain.settings import Settings
from . import use_cases
from .ports import Log, MouseGateway, NullLog, Scheduler, TaskRunner
from .use_cases import DeviceSummary

POLL_KEY = "pulsar-mouse-poll"


@dataclass(frozen=True)
class View:
    """What subscribers are shown: the last reading, values asked for, and why there is no reading."""

    device: DeviceInfo | None = None  # the device read last (kept while the mouse sleeps)
    settings: Settings | None = None  # the last reading
    pending: tuple[tuple[str, Any], ...] = ()  # values asked for and not yet confirmed by the mouse
    asleep: bool = False  # the last read found the mouse asleep (settings are from before)
    error: str | None = None  # why there is no reading (no dongle, device not connected, ...)

    def value(self, kind: str) -> Any:
        """The value to show: the one asked for, else the mouse's."""
        for k, v in self.pending:
            if k == kind:
                return v
        return current_value(self.settings, kind) if self.settings else None

    def choices(self, kind: str) -> tuple:
        return choices_for(self.settings, kind) if self.settings else ()

    def can_change(self, kind: str) -> bool:
        s = self.settings
        return bool(s and s.link.can_write and self.choices(kind) and self.value(kind) is not None)

    def is_pending(self, kind: str) -> bool:
        return any(k == kind for k, _ in self.pending)

    @property
    def model(self) -> MouseModel | None:
        return self.settings.model if self.settings else None

    @property
    def steps(self) -> tuple[int, ...]:
        return self.settings.steps if self.settings else ()

    @property
    def active(self) -> int | None:
        return self.value("step")

    @property
    def dpi(self) -> int | None:
        a = self.active
        return self.steps[a - 1] if a and 1 <= a <= len(self.steps) else None

    @property
    def percent(self) -> int | None:
        return self.settings.battery if self.settings else None

    @property
    def charging(self) -> bool:
        return bool(self.settings and self.settings.charging)


ViewListener = Callable[[View], None]


def start_thread(job: Callable[[], None]) -> None:
    """The default task runner: a daemon thread per job."""
    threading.Thread(target=job, daemon=True).start()


class MouseMonitor:
    poll_interval = 30.0  # seconds

    def __init__(
        self,
        device_id: str,
        gateway: MouseGateway,
        run_in_background: TaskRunner = start_thread,
        registry: MonitorRegistry | None = None,
        log: Log | None = None,
    ):
        self.device_id = device_id
        self.gateway = gateway
        self._run = run_in_background
        self._registry = registry
        self._log = log or NullLog()
        self._lock = threading.Lock()
        self._subscribers: dict[str, ViewListener] = {}
        self._scheduler: Scheduler | None = None
        self._view = View()
        self._pending: dict[str, Any] = {}
        self._callbacks: dict[str, Callable[[bool], None] | None] = {}
        self._writing = False
        self._generation = 0  # counts changes asked for and written: a poll that began before one is dropped
        self._last_logged: str | None = None

    @property
    def poll_key(self) -> str:
        return f"{POLL_KEY}:{self.device_id}" if self.device_id else POLL_KEY

    @property
    def subscribers(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._subscribers)

    # --- talking to the device (through the use cases) ---
    def _read(self) -> use_cases.Reading:
        return use_cases.read_device(self.gateway, self.device_id)

    def _write(self, kind: str, value: Any) -> use_cases.Reading:
        return use_cases.change_device(self.gateway, self.device_id, kind, value)

    # --- subscribers ---
    def view(self) -> View:
        with self._lock:
            return self._view

    def subscribe(self, key: str, callback: ViewListener, scheduler: Scheduler) -> None:
        """Get every new view; the first subscriber starts the polling on `scheduler`."""
        with self._lock:
            first = not self._subscribers
            self._subscribers[key] = callback
            view = self._view
        if first:  # before the first view: a key that cannot be drawn must not keep the polling from starting
            self._scheduler = scheduler
            scheduler.set_interval(self.poll_key, self.poll_interval * 1000, self.refresh)
        self._show(key, callback, view)
        if first or view.settings is None:
            self.refresh()

    def unsubscribe(self, key: str) -> None:
        with self._lock:
            had = self._subscribers.pop(key, None) is not None
            scheduler = self._scheduler if had and not self._subscribers else None
            if scheduler is not None:
                self._scheduler = None
        if scheduler is not None:  # the last one left: stop polling
            scheduler.clear_interval(self.poll_key)

    def _publish(self) -> None:
        with self._lock:
            view, callbacks = self._view, list(self._subscribers.items())
        for key, callback in callbacks:
            self._show(key, callback, view)

    def _show(self, key: str, callback: ViewListener, view: View) -> None:
        try:
            callback(view)
        except Exception as e:  # one key that cannot be drawn or sent must not stop the others or the poller
            self._log.error(f"showing {key}: {e!r}")

    def _stale(self, generation: int) -> bool:
        """Whether a poll that began at `generation` must be dropped (call under the lock)."""
        return self._writing or generation != self._generation

    def _log_once(self, message: str) -> None:
        if message != self._last_logged:  # the mouse sleeps a lot: do not log the same thing every poll
            self._log.warning(message)
            self._last_logged = message

    def _share(self, reading: use_cases.Reading) -> None:
        if self._registry is not None:
            self._registry.share(self, reading)

    def follows(self, device: DeviceInfo) -> bool:
        """Whether this monitor shows that device (its last reading came from it)."""
        with self._lock:
            shown = self._view.device
        return shown is not None and shown.id == device.id

    def accept(self, reading: use_cases.Reading) -> None:
        """A fresh reading of this monitor's device, made by another monitor."""
        with self._lock:
            if self._writing or not self._subscribers:
                return
            self._view = View(device=reading.device, settings=reading.settings)
        self._publish()

    # --- reading ---
    def refresh(self) -> None:
        """Read the device in the background and publish the result."""
        with self._lock:
            generation = self._generation

        def job():
            name = self.device_id or "the first device"
            try:
                reading = self._read()
            except MouseAsleep as e:
                self._log_once(f"mouse asleep ({name}): {e}")
                with self._lock:
                    if self._stale(generation):
                        return
                    old = self._view
                    self._view = View(old.device, old.settings, asleep=True, error=None if old.settings else "asleep")
            except Exception as e:
                self._log_once(f"cannot read {name}: {e}")
                with self._lock:
                    if self._stale(generation):
                        return
                    self._view = View(error=str(e))
            else:
                self._last_logged = None
                with self._lock:
                    if self._stale(generation):
                        return  # the writer reads back itself, or a change was asked for since this poll began
                    self._view = View(device=reading.device, settings=reading.settings)
                self._share(reading)
            self._publish()

        self._run(job)

    # --- changing settings ---
    def request(self, kind: str, value: Any, on_result: Callable[[bool], None] | None = None) -> bool:
        """Ask for `kind` = `value`. Returns False when it cannot be changed (no reading, unknown mouse, ...).

        `on_result(ok)` runs once the mouse confirmed (or refused) the last value asked for this setting.
        """
        with self._lock:
            view = self._view
            if not view.can_change(kind):
                return False
            if value == view.value(kind) and kind not in self._pending:
                return True  # already there: nothing to write
            self._pending[kind] = value
            self._callbacks[kind] = on_result
            self._generation += 1
            self._view = replace(view, pending=tuple(self._pending.items()))
            start = not self._writing
            self._writing = True
        if start:
            self._run(self._write_loop)  # before publishing: a failing subscriber cannot keep it from starting
        self._publish()
        return True

    def move(self, kind: str, delta: int, wrap: bool = False, on_result: Callable[[bool], None] | None = None) -> bool:
        """Ask for the value `delta` choices away from the current one (clamped at the ends, or wrapping around)."""
        view = self.view()
        if delta == 0 or not view.can_change(kind):
            return False
        value = step_value(view.choices(kind), view.value(kind), delta, wrap)
        return self.request(kind, value, on_result)

    def toggle(self, kind: str, on_result: Callable[[bool], None] | None = None) -> bool:
        """Switch an on / off setting."""
        view = self.view()
        if not view.can_change(kind):
            return False
        return self.request(kind, not view.value(kind), on_result)

    def _report(self, callback: Callable[[bool], None] | None, ok: bool) -> None:
        if callback is not None:
            try:
                callback(ok)
            except Exception as e:
                self._log.error(f"after the change: {e!r}")

    def _write_loop(self) -> None:
        done = False
        try:
            while True:
                with self._lock:
                    if not self._pending:
                        self._writing = False
                        done = True
                        return
                    kind, want = next(iter(self._pending.items()))
                try:
                    reading = self._write(kind, want)
                except Exception as e:
                    self._log.error(f"{kind} {want}: {e}")
                    with self._lock:
                        callback = None
                        if self._pending.get(kind) == want:  # nobody asked for another value meanwhile
                            del self._pending[kind]
                            callback = self._callbacks.pop(kind, None)
                        self._generation += 1
                        old = self._view
                        self._view = View(old.device, old.settings, pending=tuple(self._pending.items()))
                    self._publish()
                    self._report(callback, False)
                    continue
                with self._lock:
                    callback = None
                    if self._pending.get(kind) == want:
                        del self._pending[kind]
                        callback = self._callbacks.pop(kind, None)
                    self._generation += 1
                    self._view = View(reading.device, reading.settings, pending=tuple(self._pending.items()))
                self._log.info(f"{reading.device.name}: {kind} = {want}")
                self._publish()
                self._share(reading)
                self._report(callback, True)
        finally:
            if not done:  # something unexpected: never leave the writer running, nor writes the user did not just ask
                with self._lock:
                    self._writing = False
                    self._pending.clear()
                    callbacks = [c for c in self._callbacks.values() if c is not None]
                    self._callbacks.clear()
                    self._view = replace(self._view, pending=())
                try:
                    self._publish()  # keys stop showing the dropped changes
                except Exception:  # already failing: the original error is the one to raise
                    pass
                for callback in callbacks:
                    try:
                        callback(False)
                    except Exception:
                        pass


class MonitorRegistry:
    """One monitor per device setting, and the device list for menus."""

    def __init__(
        self,
        gateway: MouseGateway,
        run_in_background: TaskRunner = start_thread,
        log: Log | None = None,
    ):
        self.gateway = gateway
        self._run = run_in_background
        self._log = log or NullLog()
        self._lock = threading.Lock()
        self._monitors: dict[str, MouseMonitor] = {}

    def monitor(self, device_id: str = "") -> MouseMonitor:
        """The monitor of a device setting ("" = the first device found)."""
        with self._lock:
            m = self._monitors.get(device_id)
            if m is None:
                m = self._monitors[device_id] = MouseMonitor(device_id, self.gateway, self._run, self, self._log)
            return m

    def share(self, source: MouseMonitor, reading: use_cases.Reading) -> None:
        with self._lock:
            others = [m for m in self._monitors.values() if m is not source]
        for m in others:
            if m.follows(reading.device):
                m.accept(reading)

    def list_devices(self, callback: Callable[[list[DeviceSummary]], None]) -> None:
        """Find the connected devices in the background and hand them to `callback` (empty when that fails)."""

        def job():
            try:
                devices = use_cases.list_devices(self.gateway)
            except Exception as e:
                self._log.warning(f"cannot list devices: {e}")
                devices = []
            callback(devices)

        self._run(job)

"""The ports: what the application needs from the outside, as protocols the adapters implement."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol

from ..domain.devices import DeviceInfo
from ..domain.link import Link
from ..domain.settings import Battery, Settings
from ..domain.writes import Write


class MouseSession(Protocol):
    """One short conversation with one device, opened by `MouseGateway.session` (one request at a time).

    `link` is who answered when the session opened (asked again every time, never cached).
    """

    @property
    def link(self) -> Link: ...

    def read_settings(self, profile: int | None = None) -> Settings: ...

    def read_battery(self) -> Battery: ...

    def read_firmware(self) -> bytes: ...

    def read_led_color(self, profile: int, stage: int) -> tuple[int, int, int]: ...

    def write(self, write: Write) -> None:
        """Send one write (it passes the write gate first); returns once the device answered."""

    def wait_busy(self) -> None:
        """Pause before asking again after a "no radio link" answer right after a write."""


class MouseGateway(Protocol):
    """Finding devices and talking to them."""

    def discover(self) -> list[DeviceInfo]:
        """Every device plugged in, identified, with stable ids, in a stable order."""

    def session(self, device: DeviceInfo) -> AbstractContextManager[MouseSession]: ...


class Scheduler(Protocol):
    """Repeating callbacks (the plugin's timer)."""

    def set_interval(self, key: str, delay_ms: float, callback: Callable[[], None]) -> None: ...

    def clear_interval(self, key: str) -> None: ...


class Log(Protocol):
    def info(self, message: str) -> None: ...

    def warning(self, message: str) -> None: ...

    def error(self, message: str) -> None: ...


class NullLog:
    """A Log that drops everything."""

    def info(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass


TaskRunner = Callable[[Callable[[], None]], None]  # runs a job off the caller's thread (or right away, in tests)

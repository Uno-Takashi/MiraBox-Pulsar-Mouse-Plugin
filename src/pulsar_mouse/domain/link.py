"""A `Link` is one connection: a dongle with a mouse behind it, or a mouse on its own cable.

Everything a caller may do over a connection (write at all, polling rates, lift-off encoding, DPI range,
battery registers, status LED) is derived from the link, never from a cached guess.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import DongleKind, LiftOffKind, MouseModel, dongle_kind, mouse_model, polling_rates


@dataclass(frozen=True)
class Link:
    """The USB PID we talk to and the mouse behind it.

    `link_pid` is a dongle PID (5402, 5403, 5404) or the mouse's own cable PID. `mouse_pid` is what the dongle
    reports (01/84; 0 = no mouse paired or no answer) or, on a cable, the cable PID itself.
    """

    link_pid: int
    mouse_pid: int

    @property
    def model(self) -> MouseModel | None:
        return mouse_model(self.mouse_pid)

    @property
    def dongle(self) -> DongleKind | None:
        return dongle_kind(self.link_pid)

    @property
    def wired(self) -> bool:
        return self.dongle is None

    @property
    def connection(self) -> str:
        """The kind of connection: "cable", "1K dongle" or "8K dongle"."""
        return "cable" if self.dongle is None else self.dongle.label

    @property
    def can_write(self) -> bool:
        """Only mice in the model table are ever written."""
        return self.model is not None

    @property
    def has_battery(self) -> bool:
        return self.model.has_battery if self.model else True

    @property
    def has_status_led(self) -> bool:
        return self.dongle is DongleKind.K8_LED

    @property
    def polling_rates(self) -> tuple[tuple[int, int], ...]:
        return polling_rates(self.dongle)

    @property
    def polling_hz_choices(self) -> tuple[int, ...]:
        return tuple(hz for hz, _ in self.polling_rates)

    @property
    def lift_off_kind(self) -> LiftOffKind:
        return self.model.lift_off if self.model else LiftOffKind.TENTHS

    @property
    def dpi_min(self) -> int:
        return self.model.dpi_min if self.model else 50

    @property
    def dpi_max(self) -> int:
        return self.model.dpi_max if self.model else 32000

    @property
    def dpi_step(self) -> int:
        return self.model.dpi_step if self.model else 10

    @property
    def button_ids(self) -> tuple[int, ...]:
        return self.model.button_ids if self.model else (0x01, 0x02, 0x03, 0x04, 0x05, 0x0B)


def identify(link_pid: int, reported_pid: int) -> Link:
    """The connection for a dongle PID (`reported_pid` = its 01/84 answer) or a cable PID (the mouse is the cable's)."""
    if dongle_kind(link_pid) is not None:
        return Link(link_pid, reported_pid)
    return Link(link_pid, link_pid)

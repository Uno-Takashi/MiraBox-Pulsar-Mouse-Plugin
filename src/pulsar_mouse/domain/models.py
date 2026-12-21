"""What the Pulsar Fusion 1.0.5.4 protocol knows about mice and dongles: the tables. Pure data, no I/O.

The tables follow AnyByte/XliteMouseControl (MIT; Sources/Models.swift): the mice of Fusion 1.0.5.4's model
list, the three dongle kinds, the polling rates each connection offers, and how each model takes its
lift-off distance.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

VID = 0x3710
INTERFACE = 3  # the USB interface that takes requests (interface 2 has the same descriptor but does not)

DPI_MIN = 50
MAX_PROFILES = 6
MAX_STEPS = 6


class LiftOffKind(Enum):
    """How a mouse takes the lift-off distance (register 07/02)."""

    TENTHS = "tenths"  # tenths of a millimetre: 0.7, 1 or 2 mm (the wireless V3 / v4 line)
    MM = "mm"  # whole millimetres: 1 or 2 mm (the older wired models)


def lift_off_choices(kind: LiftOffKind) -> tuple[int, ...]:
    """Lift-off distances (tenths of a millimetre) a kind takes."""
    return (7, 10, 20) if kind is LiftOffKind.TENTHS else (10, 20)


# Choices a user interface offers (Fusion's and XliteMouseControl's menus). The mouse takes other values in
# the ranges below too; these are the ones a knob steps through.
DEBOUNCE_CHOICES: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20)  # ms
SLEEP_CHOICES: tuple[int, ...] = (30, 60, 120, 180, 300, 600, 900)  # seconds
SLEEP_RANGE = (30, 900)  # seconds
LOW_POWER_CHOICES: tuple[int, ...] = (5, 10, 15, 20, 25, 30)  # percent
LOW_POWER_MAX = 100
LED_EFFECTS = {0: "off", 1: "steady", 2: "breathing"}
LED_SPEED_MAX = 100
DONGLE_LED_MODES = {1: "connection status", 2: "battery warning only"}


@dataclass(frozen=True)
class MouseModel:
    """One mouse of Pulsar Fusion 1.0.5.4's model list."""

    name: str  # "Pulsar X2H V3"
    pid: int  # its cable PID, which is also what a dongle reports for it (01/84)
    dpi_max: int
    dpi_step: int
    has_battery: bool
    right_buttons: bool  # X2A: two side buttons on the right (button ids 6 and 7)
    lift_off: LiftOffKind
    tested: bool  # confirmed on real hardware by XliteMouseControl (only the Xlite v4)

    dpi_min = DPI_MIN

    @property
    def short_name(self) -> str:
        """The name without the brand: "X2H V3"."""
        return self.name.removeprefix("Pulsar ")

    @property
    def button_ids(self) -> tuple[int, ...]:
        """Button ids: left, right, middle, back, forward, (X2A: right side 6, 7), DPI (0x0B)."""
        if self.right_buttons:
            return (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0B)
        return (0x01, 0x02, 0x03, 0x04, 0x05, 0x0B)

    @property
    def lift_off_choices(self) -> tuple[int, ...]:
        """The lift-off distances this model takes, in tenths of a millimetre."""
        return lift_off_choices(self.lift_off)

    @property
    def debounce_max(self) -> int:
        """The longest debounce time (ms) written: 20 on the tested Xlite v4, Fusion's 15 on the others."""
        return 20 if self.tested else 15

    @property
    def debounce_choices(self) -> tuple[int, ...]:
        return tuple(ms for ms in DEBOUNCE_CHOICES if ms <= self.debounce_max)


def _wireless(name: str, pid: int, right: bool = False, tested: bool = False) -> MouseModel:
    return MouseModel(name, pid, 32000, 10, True, right, LiftOffKind.TENTHS, tested)


def _wired(name: str, pid: int, right: bool = False) -> MouseModel:
    return MouseModel(name, pid, 26000, 50, False, right, LiftOffKind.MM, False)


MOUSE_MODELS: tuple[MouseModel, ...] = (
    _wired("Pulsar Xlite V3 Wired", 0x1401),
    _wired("Pulsar X2 V2 Wired", 0x1402),
    _wired("Pulsar X2H Wired", 0x1403),
    _wired("Pulsar X2A Wired", 0x1404, right=True),
    _wireless("Pulsar Xlite v4", 0x3401, tested=True),
    _wireless("Pulsar X2 V3", 0x3402),
    _wireless("Pulsar X2H V3", 0x3403),
    _wireless("Pulsar X2A V3", 0x3404, right=True),
    _wireless("Pulsar X3", 0x3409),
    _wireless("Pulsar X3 LHD", 0x3410),
    _wireless("Pulsar Feinmann F01", 0x3413),
)
MODELS: dict[int, MouseModel] = {m.pid: m for m in MOUSE_MODELS}


def mouse_model(pid: int) -> MouseModel | None:
    """The model with this PID, or None (a mouse of another protocol, or no mouse)."""
    return MODELS.get(pid)


class DongleKind(Enum):
    """The three dongles of the protocol, by USB PID."""

    K1 = 0x5402  # 1K dongle: up to 1000 Hz
    K8_LED = 0x5403  # 8K dongle with a status LED (register 08/09)
    K8 = 0x5404  # 8K dongle without the LED

    @property
    def label(self) -> str:
        return "1K dongle" if self is DongleKind.K1 else "8K dongle"

    @property
    def has_status_led(self) -> bool:
        return self is DongleKind.K8_LED


def dongle_kind(pid: int) -> DongleKind | None:
    try:
        return DongleKind(pid)
    except ValueError:
        return None


DONGLE_PIDS: tuple[int, ...] = tuple(k.value for k in DongleKind)
CABLE_PIDS: tuple[int, ...] = tuple(sorted(MODELS))
# Every PID this library opens. A whitelist on purpose: Pulsar's newer line (CrazyLight, eS, signature and collab
# mice; PIDs such as 0x3414, 0x3415, 0x35xx, 0x5406, 0x5501, 0x7501, 0x9601) speaks another protocol, and frames of
# this one might hang their dongles.
MATCH_PIDS: tuple[int, ...] = CABLE_PIDS + DONGLE_PIDS

# (Hz, register code) of every polling rate the protocol knows.
ALL_POLLING_RATES: tuple[tuple[int, int], ...] = (
    (125, 0x01),
    (250, 0x02),
    (500, 0x04),
    (1000, 0x08),
    (2000, 0x10),
    (4000, 0x20),
    (8000, 0x40),
)


def polling_rates(dongle: DongleKind | None) -> tuple[tuple[int, int], ...]:
    """Polling rates of a connection: 125-1000 Hz on a cable and the 1K dongle, up to 8000 Hz on the 8K dongles."""
    if dongle in (DongleKind.K8_LED, DongleKind.K8):
        return ALL_POLLING_RATES
    return ALL_POLLING_RATES[:4]

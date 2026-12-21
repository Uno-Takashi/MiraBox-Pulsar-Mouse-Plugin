"""The simulator adapter: simulated Pulsar mice, dongles and cables that answer the same feature reports as
the real ones, behind hidapi's `enumerate()` / `open()` shape (so `HidGateway(SimulatedBus(...))` is the whole
library running on fake hardware). Used by the tests, the end-to-end test of the exe, and
PULSAR_MOUSE_SIMULATOR=1 (one 1K dongle with an X2H V3) or =multi (several devices)."""

from .devices import SimulatedBus, SimulatedCable, SimulatedDevice, SimulatedDongle
from .mouse import SimulatedMouse, SimulatedProfile
from .scenarios import multi_bus, shared_bus

__all__ = [
    "SimulatedBus",
    "SimulatedCable",
    "SimulatedDevice",
    "SimulatedDongle",
    "SimulatedMouse",
    "SimulatedProfile",
    "multi_bus",
    "shared_bus",
]

"""Ready-made simulated desks, and the shared bus that PULSAR_MOUSE_SIMULATOR selects."""

from __future__ import annotations

import threading

from .devices import SimulatedBus, SimulatedCable, SimulatedDongle
from .mouse import SimulatedMouse


def multi_bus() -> SimulatedBus:
    """A desk with several devices: an X2H V3 on a 1K dongle, an Xlite v4 on an 8K dongle with the status LED,
    an X2 V3 charging on its cable with its 8K dongle plugged in too (one merged device), and an Xlite V3 Wired."""
    x2 = SimulatedMouse(0x3402, battery=35, charging=True, steps=(800, 1600), active=1)
    return SimulatedBus(
        SimulatedDongle(SimulatedMouse(0x3403)),
        SimulatedDongle(SimulatedMouse(0x3401, battery=90, polling=0x40, lift_off=7), link_pid=0x5403),
        SimulatedDongle(x2, link_pid=0x5404),
        SimulatedCable(x2),
        SimulatedCable(SimulatedMouse(0x1401, steps=(400, 800, 1600), active=3, lift_off=20)),
    )


_shared: dict[str, SimulatedBus] = {}
_shared_lock = threading.Lock()


def shared_bus(scenario: str = "1") -> SimulatedBus:
    """The simulated bus of this process (so a write is seen by the next read): "multi" or one dongle."""
    key = "multi" if scenario == "multi" else "1"
    with _shared_lock:
        if key not in _shared:
            _shared[key] = multi_bus() if key == "multi" else SimulatedBus.single()
        return _shared[key]

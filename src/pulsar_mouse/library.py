"""The library facade: `discover()` and `open_device()` wired to the real devices (or the simulator).

This is a composition root for library users: it picks the HID backend (hidapi, or the simulated bus when
the PULSAR_MOUSE_SIMULATOR environment variable is set) and hands out application objects.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from .adapters.hid.gateway import HidapiBackend, HidBackend, HidGateway
from .application.mouse import Mouse
from .application.use_cases import find_device
from .domain.devices import DeviceInfo

# "1" = one 1K dongle with an X2H V3, "multi" = several devices (see adapters.simulator.scenarios). Unset, "", "0",
# "false", "no" or "off" mean the real devices; anything else is refused (a typo must not reach the real mouse).
SIMULATOR_ENV = "PULSAR_MOUSE_SIMULATOR"
SCENARIOS = ("1", "multi")
REAL = ("", "0", "false", "no", "off")


class SimulatorSetting(ValueError):
    """PULSAR_MOUSE_SIMULATOR names no scenario and does not say "off"."""


def default_backend(environ: Mapping[str, str] | None = None) -> HidBackend:
    """hidapi, or the shared simulated bus when PULSAR_MOUSE_SIMULATOR names a scenario. Raises SimulatorSetting
    for a value that is neither a scenario nor off."""
    scenario = (os.environ if environ is None else environ).get(SIMULATOR_ENV, "").strip().lower()
    if scenario not in SCENARIOS + REAL:
        scenarios, off = ", ".join(SCENARIOS), ", ".join(REAL[1:])
        raise SimulatorSetting(
            f"{SIMULATOR_ENV}={scenario!r} is neither a simulator scenario ({scenarios}) nor off ({off})"
        )
    if scenario in SCENARIOS:
        from .adapters.simulator import shared_bus

        return shared_bus(scenario)
    return HidapiBackend()


def gateway(backend: HidBackend | None = None) -> HidGateway:
    """The gateway over `backend` (default: `default_backend()`)."""
    return HidGateway(backend or default_backend())


def discover(backend: HidBackend | None = None) -> list[DeviceInfo]:
    """Every Pulsar dongle and cabled mouse plugged in, identified, with stable ids, in a stable order."""
    return gateway(backend).discover()


def open_device(device_id: str = "", backend: HidBackend | None = None) -> Mouse:
    """The connected device `device_id` refers to ("" = the first one), ready to read and write.

    Raises NoDongle when nothing is plugged in and DeviceNotFound when that device is not.
    """
    g = gateway(backend)
    return Mouse(find_device(g, device_id), g)

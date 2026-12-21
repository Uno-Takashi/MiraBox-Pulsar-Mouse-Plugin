"""Pulsar mice of the Pulsar Fusion 1.0.5.4 protocol, over their dongle or their cable (USB HID, no vendor software).

    from pulsar_mouse import discover, open_device

    for info in discover():                 # every dongle and cabled mouse plugged in
        print(info.id, info.name)           # "5402-3403-p1a2b3c4d5e", "X2H V3 (1K dongle)"
    mouse = open_device()                   # the first one (""), or open_device(info.id)
    s = mouse.read_settings()               # battery, DPI table, polling, lift-off, LED, ...
    mouse.set_polling_rate(1000)            # checked against the model and the connection, read back
    mouse.set_lift_off(0.7)

Layers (each imports only the ones before it): `domain` (models, encodings, write rules; pure), `application`
(use cases, ports, the shared monitor), `adapters` (hid, simulator, render, streamdock). This module and
`library` wire them for library users; `main` wires the Stream Dock plugin. See docs/protocol.md.
"""

from ._version import VERSION as __version__
from .application.mouse import Mouse
from .domain.devices import DeviceInfo, resolve
from .domain.errors import (
    BadReply,
    DeviceNotFound,
    InvalidValue,
    MouseAsleep,
    MouseChanged,
    NoAnswer,
    NoDongle,
    NotSupported,
    PulsarError,
    VerifyFailed,
)
from .domain.link import Link
from .domain.models import MODELS, DongleKind, LiftOffKind, MouseModel
from .domain.settings import Battery, Settings
from .library import SIMULATOR_ENV, discover, open_device

__all__ = [
    "MODELS",
    "SIMULATOR_ENV",
    "BadReply",
    "Battery",
    "DeviceInfo",
    "DeviceNotFound",
    "DongleKind",
    "InvalidValue",
    "LiftOffKind",
    "Link",
    "Mouse",
    "MouseAsleep",
    "MouseChanged",
    "MouseModel",
    "NoAnswer",
    "NoDongle",
    "NotSupported",
    "PulsarError",
    "Settings",
    "VerifyFailed",
    "__version__",
    "discover",
    "open_device",
    "resolve",
]

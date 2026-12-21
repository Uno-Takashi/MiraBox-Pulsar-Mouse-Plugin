"""The exceptions of the Pulsar library. Every one is a `PulsarError`."""

from __future__ import annotations


class PulsarError(Exception):
    """Base class of every error this library raises."""


class NoDongle(PulsarError):
    """No device: nothing plugged in, it cannot be opened, a transfer failed, or the hid library is missing."""


class DeviceNotFound(NoDongle):
    """The device asked for (by id) is not connected."""


class MouseAsleep(PulsarError):
    """The dongle is there but the mouse does not answer (asleep, switched off, or on its cable)."""


class NoAnswer(MouseAsleep):
    """No answer before the timeout (the mouse sleeps, or another program took the answer)."""


class BadReply(NoAnswer):
    """An answer in a shape this library does not know (treated like no answer: keep the last reading)."""


class NotSupported(PulsarError):
    """A write this mouse, connection or library does not take (unknown mouse, register never written...)."""


class InvalidValue(PulsarError, ValueError):
    """A value outside what this mouse takes (checked before anything is written)."""


class VerifyFailed(PulsarError):
    """The write was sent, but reading it back shows another value."""


class MouseChanged(PulsarError):
    """Another mouse answers than the one the device was opened for: nothing was written."""

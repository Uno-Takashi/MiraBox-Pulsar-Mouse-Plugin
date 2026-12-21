"""The typed reading (domain/settings.py)."""

from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.settings import Battery
from tests.factories import make_settings


def test_derived_values():
    s = make_settings()
    assert (s.dpi, s.polling_hz, s.lift_off_mm, s.model.short_name, s.model_pid) == (800, 1000, 1.0, "X2H V3", 0x3403)


def test_unknown_values():
    s = make_settings(Link(0x5402, 0x3414), active_step=9, polling_code=0x03, lift_off_tenths=None)
    assert (s.dpi, s.polling_hz, s.lift_off_mm, s.model) == (None, None, None, None)


def test_battery():
    assert Battery(None) == Battery(None, False) and Battery(50, True).charging

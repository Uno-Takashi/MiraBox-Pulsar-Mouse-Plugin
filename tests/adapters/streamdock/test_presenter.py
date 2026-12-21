"""The presenter (adapters/streamdock/presenter.py): from the application's View to a plain Picture."""

import pytest

from pulsar_mouse.adapters.render import Picture, draw_key
from pulsar_mouse.adapters.streamdock import presenter
from pulsar_mouse.application.monitor import View
from pulsar_mouse.domain.link import Link
from tests.factories import make_settings


def view(**changes):
    return View(settings=make_settings(**changes))


def test_label():
    assert presenter.label_text(view(), None) == "X2H V3"
    assert presenter.label_text(view(), "model") == "X2H V3"
    assert presenter.label_text(view(), "mouse") == "Mouse"
    assert presenter.label_text(View(), None) == "Mouse"


def test_dpi():
    assert presenter.picture(view(charging=True), "dpi") == Picture("X2H V3", "800", "DPI", 2, 4, 64, True)
    assert presenter.picture(View(), "dpi", "mouse") == Picture("Mouse", None, "DPI", None, 0)


@pytest.mark.parametrize(
    "control, changes, value, unit, active, count",
    [
        ("polling", {}, "1000", "Hz", 4, 4),
        ("polling", {"polling_code": 0x40}, "8000", "Hz", None, 4),  # 8000 Hz on a 1K link: no dot filled
        ("polling", {"polling_code": 0x03}, None, "Hz", None, 4),  # a code not defined
        ("lod", {"lift_off_tenths": 7}, "0.7", "mm", 1, 3),
        ("lod", {"lift_off_tenths": None}, None, "mm", None, 3),
        ("profile", {"active_profile": 2}, "2", "of 6", 2, 6),
        ("debounce", {}, "3", "ms", 4, 11),
        ("sleep", {"sleep_seconds": 30}, "30", "s", 1, 7),
        ("sleep", {"sleep_seconds": 300}, "5", "min", 5, 7),
        ("sleep", {"sleep_seconds": 90}, "1.5", "min", None, 7),
        ("low_power", {}, "10", "%", 2, 6),
    ],
)
def test_stepped_controls(control, changes, value, unit, active, count):
    p = presenter.picture(view(**changes), control)
    assert (p.value, p.unit, p.active, p.count, p.caption) == (value, unit, active, count, presenter.CAPTIONS[control])


@pytest.mark.parametrize("control", ["motion_sync", "angle_snap", "ripple"])
def test_toggles(control):
    assert presenter.picture(view(), control).value == "OFF"
    assert presenter.picture(view(**{control: True}), control).value == "ON"
    assert presenter.picture(View(), control) == Picture("Mouse", None, caption=presenter.CAPTIONS[control])


def test_a_setting_the_mouse_does_not_have():
    wired = Link(0x1401, 0x1401)
    p = presenter.picture(View(settings=make_settings(wired)), "sleep")
    assert (p.value, p.unit, p.count, p.percent) == ("N/A", "", 0, None)


def test_without_a_reading():
    p = presenter.picture(View(), "polling")
    assert (p.value, p.unit, p.caption, p.count) == (None, "Hz", "POLLING", 0)
    assert presenter.picture(View(), "profile").unit == ""


def test_pending_values_are_shown():
    p = presenter.picture(View(settings=make_settings(), pending=(("polling", 250),)), "polling")
    assert (p.value, p.active) == ("250", 2)


def test_image_url():
    assert presenter.image_url(draw_key, view(), "dpi").startswith("data:image/png;base64,")

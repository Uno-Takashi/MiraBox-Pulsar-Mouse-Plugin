"""The values a control steps through (domain/choices.py)."""

import pytest

from pulsar_mouse.domain.choices import STEPPED, TOGGLES, choices_for, current_value, step_value
from pulsar_mouse.domain.link import Link
from tests.factories import make_settings


@pytest.mark.parametrize(
    "choices, current, delta, wrap, want",
    [
        ((1, 2, 3, 4), 2, 1, False, 3),
        ((1, 2, 3, 4), 4, 1, False, 4),
        ((1, 2, 3, 4), 4, 1, True, 1),
        ((1, 2, 3, 4), 1, -1, True, 4),
        ((1, 2, 3, 4), 1, -3, False, 1),
        ((125, 250, 500, 1000), 8000, -1, False, 1000),  # 8000 Hz from an 8K dongle, now on a cable
        ((125, 250, 500, 1000), 8000, 1, False, 8000),  # nothing above it: stays
        ((125, 250, 500, 1000), 8000, 1, True, 125),
        ((7, 10, 20), 15, 1, False, 20),
        ((7, 10, 20), 15, -1, False, 10),
        ((7, 10, 20), 5, -1, False, 5),
        ((7, 10, 20), 5, -1, True, 20),
        ((7, 10, 20), None, 1, False, 7),
        ((7, 10, 20), None, -1, False, 20),
        ((), 1, 1, False, None),
        ((1, 2), 1, 0, False, None),
    ],
)
def test_step_value(choices, current, delta, wrap, want):
    assert step_value(choices, current, delta, wrap) == want


def test_choices_per_model_and_connection():
    x2h = make_settings()
    xlite_8k = make_settings(Link(0x5403, 0x3401))
    wired = make_settings(Link(0x1401, 0x1401), lift_off_raw=(0, 0))
    unknown = make_settings(Link(0x5402, 0x3414))
    assert choices_for(x2h, "polling") == (125, 250, 500, 1000)
    assert choices_for(xlite_8k, "polling")[-1] == 8000
    assert choices_for(x2h, "lod") == (0.7, 1.0, 2.0) and choices_for(wired, "lod") == (1.0, 2.0)
    assert choices_for(unknown, "lod") == () and choices_for(unknown, "debounce") == ()
    assert choices_for(x2h, "debounce")[-1] == 15 and choices_for(xlite_8k, "debounce")[-1] == 20
    assert choices_for(wired, "sleep") == () and choices_for(x2h, "sleep")[0] == 30
    assert choices_for(wired, "low_power") == () and choices_for(x2h, "low_power")[-1] == 30
    assert choices_for(x2h, "profile") == (1, 2, 3, 4, 5, 6) and choices_for(x2h, "step") == (1, 2, 3, 4)
    for kind in TOGGLES:
        assert choices_for(x2h, kind) == (False, True)
    with pytest.raises(KeyError):
        choices_for(x2h, "nope")


def test_current_values():
    s = make_settings(motion_sync=True, polling_code=0x04, lift_off_tenths=7)
    assert [current_value(s, k) for k in STEPPED] == [2, 1, 500, 0.7, 3, 60, 10]
    assert [current_value(s, k) for k in TOGGLES] == [True, False, False]

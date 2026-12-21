"""The write rules (domain/gate.py): what may be written over which connection."""

import pytest

from pulsar_mouse.domain import gate
from pulsar_mouse.domain.link import Link

X2H_1K = Link(0x5402, 0x3403)
XLITE_1K = Link(0x5402, 0x3401)
XLITE_8K_LED = Link(0x5403, 0x3401)
X2_8K = Link(0x5404, 0x3402)
WIRED = Link(0x1401, 0x1401)
UNKNOWN = Link(0x5402, 0x3414)


def verdict(link, category, register, sub, profile=0, payload=()):
    return gate.write_verdict(category, register, list(payload), link)


def test_reads_always_pass():
    assert verdict(UNKNOWN, 0x07, 0x82, 0x03, profile=5) is None
    assert verdict(X2H_1K, 0x01, 0x8C, 0x01) is None  # a read of the reset register is still a read


def test_the_allowed_writes_are_the_confirmed_ones_minus_buttons_and_macros():
    assert gate.ALLOWED_WRITES == {
        0x0109,
        0x0206,
        0x0303,
        0x0304,
        0x0403,
        0x0501,
        0x0504,
        0x0505,
        0x0702,
        0x0703,
        0x0704,
        0x0705,
        0x0805,
        0x0808,
        0x0809,
    }
    assert not gate.NEVER_WRITTEN & gate.CONFIRMED_WRITES


@pytest.mark.parametrize(
    "category, register",
    [(0x01, 0x0C), (0x02, 0x05), (0x05, 0x02), (0x04, 0x01), (0x06, 0x03), (0x06, 0x06), (0x09, 0x01)],
)
def test_resets_buttons_macros_and_unknown_registers_are_refused(category, register):
    assert verdict(XLITE_1K, category, register, 0x01, profile=1, payload=[1]) is not None


def test_unknown_mouse_is_never_written():
    assert "unknown mouse" in verdict(UNKNOWN, 0x05, 0x01, 0x02, profile=1, payload=[1])


def test_polling_codes_per_connection():
    assert verdict(XLITE_1K, 0x01, 0x09, 0x02, payload=[0x08]) is None
    assert verdict(XLITE_1K, 0x01, 0x09, 0x02, payload=[0x40]) is not None  # 8000 Hz on the 1K dongle
    assert verdict(XLITE_8K_LED, 0x01, 0x09, 0x02, payload=[0x40]) is None
    assert verdict(WIRED, 0x01, 0x09, 0x02, payload=[0x10]) is not None
    assert verdict(XLITE_1K, 0x01, 0x09, 0x02, payload=[0x03]) is not None  # not a code at all


def test_status_led_only_on_the_5403():
    assert verdict(XLITE_8K_LED, 0x08, 0x09, 0x02, profile=1, payload=[1]) is None
    assert verdict(XLITE_1K, 0x08, 0x09, 0x02, profile=1, payload=[1]) is not None
    assert verdict(X2_8K, 0x08, 0x09, 0x02, profile=1, payload=[1]) is not None


def test_power_registers_only_with_a_battery():
    assert verdict(WIRED, 0x08, 0x05, 0x03, payload=[60, 0]) is not None
    assert verdict(WIRED, 0x08, 0x08, 0x02, payload=[10]) is not None
    assert verdict(X2H_1K, 0x08, 0x05, 0x03, payload=[60, 0]) is None


def test_lift_off_encodings_per_model():
    assert verdict(X2H_1K, 0x07, 0x02, 0x03, profile=1, payload=[0x02, 7]) is None
    assert verdict(X2H_1K, 0x07, 0x02, 0x03, profile=1, payload=[0x02, 15]) is not None
    assert verdict(X2H_1K, 0x07, 0x02, 0x03, profile=1, payload=[0x01, 0x01]) is not None
    assert verdict(WIRED, 0x07, 0x02, 0x03, profile=1, payload=[0x01, 0x01]) is None
    assert verdict(WIRED, 0x07, 0x02, 0x03, profile=1, payload=[0x02, 20]) is not None


def test_debounce_range():
    assert verdict(X2H_1K, 0x04, 0x03, 0x03, payload=[15]) is None
    assert verdict(X2H_1K, 0x04, 0x03, 0x03, payload=[20]) is not None
    assert verdict(XLITE_1K, 0x04, 0x03, 0x03, payload=[20]) is None
    assert verdict(XLITE_1K, 0x04, 0x03, 0x03, payload=[21]) is not None


def test_a_write_without_payload_is_judged_on_zeros():
    assert verdict(XLITE_1K, 0x01, 0x09, 0x02) is not None  # polling code 0 does not exist
    assert verdict(X2H_1K, 0x02, 0x06, 0x01, profile=2) is None  # the profile switch has no payload

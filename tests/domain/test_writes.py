"""Planning a change (domain/writes.py): validation, the writes, the verification, the no-op cases."""

from dataclasses import replace

import pytest

from pulsar_mouse.domain import writes
from pulsar_mouse.domain.errors import InvalidValue, NotSupported
from pulsar_mouse.domain.gate import ALLOWED_WRITES, write_verdict
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.writes import Write
from tests.factories import X2H_1K, make_settings

XLITE_8K_LED = Link(0x5403, 0x3401)
WIRED = Link(0x1402, 0x1402)


def apply_plan(p, s):
    """What the settings would look like if the mouse took the plan (a tiny model of the registers)."""
    for w in p.writes:
        key, pl = (w.category, w.register), w.payload
        if key == (0x05, 0x01):
            s = replace(s, active_step=pl[0], active_out_of_range=False)
        elif key == (0x02, 0x06):
            s = replace(s, active_profile=w.profile, profile=w.profile)
        elif key == (0x05, 0x04):
            n = pl[1]
            xs = tuple(pl[3 + i * 5] | pl[4 + i * 5] << 8 for i in range(n))
            ys = tuple(pl[5 + i * 5] | pl[6 + i * 5] << 8 for i in range(n))
            s = replace(s, active_step=pl[0], steps=xs, steps_y=ys)
        elif key == (0x01, 0x09):
            s = replace(s, polling_code=pl[0])
        elif key == (0x07, 0x02):
            s = replace(s, lift_off_raw=(pl[0], pl[1]) if s.link.lift_off_kind.value == "tenths" else (pl[1], 0))
        elif key in ((0x07, 0x04), (0x07, 0x03), (0x07, 0x05)):
            name = {0x04: "angle_snap", 0x03: "ripple", 0x05: "motion_sync"}[w.register]
            s = replace(s, **{name: bool(pl[0])})
        elif key == (0x04, 0x03):
            s = replace(s, debounce_ms=pl[0])
        elif key == (0x08, 0x05):
            s = replace(s, sleep_seconds=pl[0] | pl[1] << 8)
        elif key == (0x08, 0x08):
            s = replace(s, low_power=pl[0])
        elif key == (0x08, 0x09):
            s = replace(s, dongle_led=pl[0])
        elif key == (0x03, 0x04):
            s = replace(s, led_effect=pl[1], led_speed=pl[4])
        elif key == (0x03, 0x03):
            s = replace(s, led_brightness=pl[1])
    return s


def check(p, s):
    """Every write passes the gate, and the plan verifies once applied (and not before)."""
    assert p.writes and p.what
    for w in p.writes:
        assert (w.category << 8 | w.register) in ALLOWED_WRITES
        assert write_verdict(w.category, w.register, w.payload, s.link) is None
    assert not p.verify(s)
    assert p.verify(apply_plan(p, s))
    return p


# --- validation helpers ---


@pytest.mark.parametrize("value", [True, 1.0, "1", 0, 11, None])
def test_check_int_refuses(value):
    with pytest.raises(InvalidValue):
        writes.check_int("x", value, 1, 10)


def test_check_int_accepts():
    assert writes.check_int("x", 10, 1, 10) == 10


@pytest.mark.parametrize("rgb", [(1, 2), (1, 2, 3, 4), (0, 0, 256), (0, -1, 0), 5, "abc"])
def test_check_color_refuses(rgb):
    with pytest.raises(InvalidValue):
        writes.check_color(rgb)


def test_check_color_accepts_lists():
    assert writes.check_color([1, 2, 3]) == (1, 2, 3)


@pytest.mark.parametrize(
    "setting, value, options",
    [
        ("factory_reset", 1, {}),
        ("step", 1, {"profile": 7}),
        ("profile", 0, {}),
        ("ripple", 1, {}),
        ("lod", "1", {}),
        ("lod", True, {}),
        ("dpi_steps", [], {}),
        ("dpi_steps", [400] * 7, {}),
        ("led_effect", 3, {}),
        ("led_effect", 1, {"speed": 101}),
        ("led_brightness", 256, {}),
        ("led_color", (1, 2), {}),
        ("dongle_led", 0, {}),
    ],
)
def test_check_static_refuses(setting, value, options):
    with pytest.raises(InvalidValue):
        writes.check_static(setting, value, **options)


@pytest.mark.parametrize(
    "setting, value",
    [("step", 3), ("profile", 2), ("ripple", True), ("lod", 0.7), ("dpi_steps", [400]), ("led_effect", 2),
     ("led_brightness", 9), ("led_color", (1, 2, 3)), ("dongle_led", 2), ("polling", 500)],
)  # fmt: skip
def test_check_static_accepts(setting, value):
    writes.check_static(setting, value, profile=1, speed=50)


# --- DPI and profiles ---


def test_active_step():
    s = make_settings()
    p = check(writes.plan_active_step(X2H_1K, s, 4), s)
    assert p.writes == (Write(0x05, 0x01, 0x02, 1, (4,)),)
    assert writes.plan_active_step(X2H_1K, s, 2) is None
    with pytest.raises(InvalidValue):
        writes.plan_active_step(X2H_1K, s, 5)


def test_active_step_repairs_an_out_of_range_step():
    s = make_settings(active_step=4, active_out_of_range=True)
    check(writes.plan_active_step(X2H_1K, s, 4), s)


def test_active_profile():
    s = make_settings(profile_count=4)
    p = check(writes.plan_active_profile(X2H_1K, s, 3), s)
    assert p.writes == (Write(0x02, 0x06, 0x01, 3, ()),)
    assert writes.plan_active_profile(X2H_1K, s, 1) is None
    with pytest.raises(InvalidValue):
        writes.plan_active_profile(X2H_1K, s, 5)


def test_dpi_of_the_active_and_another_step():
    s = make_settings()
    p = check(writes.plan_dpi(X2H_1K, s, 1230), s)
    assert p.writes[0].payload[:2] == (2, 4) and len(p.writes) == 1
    assert apply_plan(p, s).steps == (400, 1230, 1600, 3200)
    check(writes.plan_dpi(X2H_1K, s, 6400, step=4), s)
    assert writes.plan_dpi(X2H_1K, s, 800) is None


def test_dpi_on_an_out_of_range_step_also_sets_the_active_step():
    s = make_settings(active_out_of_range=True)
    p = writes.plan_dpi(X2H_1K, s, 800)
    assert [(w.category, w.register) for w in p.writes] == [(0x05, 0x04), (0x05, 0x01)]


@pytest.mark.parametrize("value", [40, 32010, 1234, "800", True])
def test_dpi_off_the_model_range(value):
    with pytest.raises(InvalidValue):
        writes.plan_dpi(X2H_1K, make_settings(), value)


def test_dpi_of_a_step_that_does_not_exist():
    with pytest.raises(InvalidValue):
        writes.plan_dpi(X2H_1K, make_settings(), 800, step=5)


def test_wired_dpi_range():
    s = make_settings(WIRED)
    check(writes.plan_dpi(WIRED, s, 26000), s)
    for bad in (26050, 1230):
        with pytest.raises(InvalidValue):
            writes.plan_dpi(WIRED, s, bad)


def test_dpi_steps_keep_the_y_of_unchanged_steps():
    s = make_settings(steps_y=(300, 800, 1600, 3200))
    p = check(writes.plan_dpi_steps(X2H_1K, s, [400, 900, 1600], active=3), s)
    after = apply_plan(p, s)
    assert after.steps == (400, 900, 1600) and after.steps_y == (300, 900, 1600) and after.active_step == 3
    assert p.writes[1] == Write(0x05, 0x01, 0x02, 1, (3,))


def test_dpi_steps_keep_values_off_the_grid_that_are_already_there():
    s = make_settings(steps=(55, 800), steps_y=(55, 800), active_step=1)
    check(writes.plan_dpi_steps(X2H_1K, s, [55, 800, 1600]), s)
    with pytest.raises(InvalidValue):
        writes.plan_dpi_steps(X2H_1K, s, [56, 800])


def test_dpi_steps_clamp_the_kept_step_and_check_the_count():
    s = make_settings(active_step=4)
    assert apply_plan(writes.plan_dpi_steps(X2H_1K, s, [400, 800]), s).active_step == 2
    for values in ([], [400] * 7):
        with pytest.raises(InvalidValue):
            writes.plan_dpi_steps(X2H_1K, s, values)
    with pytest.raises(InvalidValue):
        writes.plan_dpi_steps(X2H_1K, s, [400, 800], active=3)


def test_dpi_steps_unchanged():
    assert writes.plan_dpi_steps(X2H_1K, make_settings(), [400, 800, 1600, 3200]) is None


# --- sensor and timing ---


def test_polling_per_connection():
    s = make_settings()
    p = check(writes.plan_polling(X2H_1K, s, 500), s)
    assert p.writes == (Write(0x01, 0x09, 0x02, 0, (0x04,)),)
    assert writes.plan_polling(X2H_1K, s, 1000) is None
    with pytest.raises(InvalidValue, match="1K dongle"):
        writes.plan_polling(X2H_1K, s, 8000)
    with pytest.raises(InvalidValue):
        writes.plan_polling(X2H_1K, s, 333)
    s8 = make_settings(XLITE_8K_LED)
    check(writes.plan_polling(XLITE_8K_LED, s8, 8000), s8)


@pytest.mark.parametrize("mm, raw", [(0.7, (2, 7)), (2, (2, 20)), (2.0, (2, 20))])
def test_lift_off_tenths(mm, raw):
    s = make_settings()
    p = check(writes.plan_lift_off(X2H_1K, s, mm), s)
    assert p.writes[0].payload == raw


def test_lift_off_already_there():
    assert writes.plan_lift_off(X2H_1K, make_settings(), 1.0) is None


def test_lift_off_whole_millimetres():
    s = make_settings(WIRED, lift_off_raw=(0, 0))
    p = check(writes.plan_lift_off(WIRED, s, 2), s)
    assert p.writes[0].payload == (0x01, 0x01)
    assert writes.plan_lift_off(WIRED, s, 1) is None
    with pytest.raises(InvalidValue):
        writes.plan_lift_off(WIRED, s, 0.7)


@pytest.mark.parametrize("mm", [1.5, 0.75, 3, 0])
def test_lift_off_refuses_other_distances(mm):
    with pytest.raises(InvalidValue):
        writes.plan_lift_off(X2H_1K, make_settings(), mm)


def test_lift_off_on_an_unknown_mouse_lists_no_choices():
    with pytest.raises(InvalidValue, match=r"\[\]"):
        writes.plan_lift_off(Link(0x5402, 0x3414), make_settings(Link(0x5402, 0x3414)), 1.5)


@pytest.mark.parametrize("setting, register", list(writes.SWITCHES.items()))
def test_switches(setting, register):
    s = make_settings()
    p = check(writes.plan_switch(X2H_1K, s, setting, True), s)
    assert p.writes == (Write(0x07, register, 0x02, 0, (1,)),)
    assert writes.plan_switch(X2H_1K, s, setting, False) is None
    on = replace(s, **{setting: True})
    assert apply_plan(writes.plan_switch(X2H_1K, on, setting, False), on) == s
    with pytest.raises(InvalidValue):
        writes.plan_switch(X2H_1K, s, setting, 1)


def test_debounce():
    s = make_settings()
    check(writes.plan_debounce(X2H_1K, s, 8), s)
    assert writes.plan_debounce(X2H_1K, s, 3) is None
    for bad in (16, -1):
        with pytest.raises(InvalidValue):
            writes.plan_debounce(X2H_1K, s, bad)
    xlite = make_settings(Link(0x5402, 0x3401))
    check(writes.plan_debounce(xlite.link, xlite, 20), xlite)
    with pytest.raises(InvalidValue):
        writes.plan_debounce(Link(0x5402, 0x3414), s, 16)


# --- power ---


def test_sleep_timer():
    s = make_settings()
    p = check(writes.plan_sleep(X2H_1K, s, 300), s)
    assert p.writes[0].payload == (0x2C, 0x01)
    assert writes.plan_sleep(X2H_1K, s, 60) is None
    for bad in (29, 901):
        with pytest.raises(InvalidValue):
            writes.plan_sleep(X2H_1K, s, bad)


def test_low_power():
    s = make_settings()
    check(writes.plan_low_power(X2H_1K, s, 25), s)
    assert writes.plan_low_power(X2H_1K, s, 10) is None
    with pytest.raises(InvalidValue):
        writes.plan_low_power(X2H_1K, s, 101)


def test_no_power_settings_on_a_wired_only_mouse():
    s = make_settings(WIRED)
    with pytest.raises(NotSupported, match="X2 V2 Wired"):
        writes.plan_sleep(WIRED, s, 60)
    with pytest.raises(NotSupported):
        writes.plan_low_power(WIRED, s, 10)


# --- lighting ---


def test_led_effect():
    s = make_settings()
    p = check(writes.plan_led_effect(X2H_1K, s, 2), s)
    assert p.writes == (Write(0x03, 0x04, 0x0F, 1, (0x01, 2, 0, 0, 50)),)  # breathing needs a speed
    breathing = make_settings(led_effect=2, led_speed=50)
    check(writes.plan_led_effect(X2H_1K, breathing, 2, speed=80), breathing)
    assert writes.plan_led_effect(X2H_1K, s, 1) is None
    check(writes.plan_led_effect(X2H_1K, s, 0), s)
    for effect, speed in ((3, None), (1, 101)):
        with pytest.raises(InvalidValue):
            writes.plan_led_effect(X2H_1K, s, effect, speed)


def test_an_led_effect_on_a_dark_led_turns_the_brightness_up():
    s = make_settings(led_effect=0, led_brightness=0)
    p = check(writes.plan_led_effect(X2H_1K, s, 1), s)
    assert p.writes[1] == Write(0x03, 0x03, 0x03, 1, (0x01, 128))


def test_led_brightness():
    s = make_settings()
    check(writes.plan_led_brightness(X2H_1K, s, 40), s)
    assert writes.plan_led_brightness(X2H_1K, s, 128) is None
    with pytest.raises(InvalidValue):
        writes.plan_led_brightness(X2H_1K, s, 256)


def test_led_color_write():
    assert writes.led_color_write(make_settings(profile=3), 2, (1, 2, 3)) == Write(0x05, 0x05, 0x05, 3, (2, 1, 2, 3))


def test_dongle_led_only_behind_the_5403():
    s = make_settings(XLITE_8K_LED, dongle_led=1, active_profile=2, profile=2)
    p = check(writes.plan_dongle_led(XLITE_8K_LED, s, 2), s)
    assert p.writes == (Write(0x08, 0x09, 0x02, 2, (2,)),)  # under the active profile
    assert writes.plan_dongle_led(XLITE_8K_LED, s, 1) is None
    with pytest.raises(NotSupported):
        writes.plan_dongle_led(X2H_1K, make_settings(), 2)
    with pytest.raises(InvalidValue):
        writes.plan_dongle_led(XLITE_8K_LED, s, 0)


# --- by name ---


@pytest.mark.parametrize(
    "setting, value, options",
    [
        ("step", 1, {}),
        ("profile", 2, {}),
        ("dpi", 1000, {"step": 1}),
        ("dpi_steps", [400, 800], {"active": 1}),
        ("polling", 250, {}),
        ("lod", 0.7, {}),
        ("angle_snap", True, {}),
        ("ripple", True, {}),
        ("motion_sync", True, {}),
        ("debounce", 4, {}),
        ("sleep", 900, {}),
        ("low_power", 30, {}),
        ("led_effect", 2, {"speed": 10}),
        ("led_brightness", 1, {}),
    ],
)
def test_plan_by_name(setting, value, options):
    s = make_settings()
    check(writes.plan(setting, X2H_1K, s, value, **options), s)


def test_plan_by_name_for_the_dongle_led_and_unknown_names():
    s = make_settings(XLITE_8K_LED, dongle_led=1)
    check(writes.plan("dongle_led", XLITE_8K_LED, s, 2), s)
    for name in ("led_color", "factory_reset"):
        with pytest.raises(InvalidValue):
            writes.plan(name, X2H_1K, make_settings(), 1)

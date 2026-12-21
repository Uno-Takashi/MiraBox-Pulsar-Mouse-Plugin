"""The model, dongle and polling tables (domain/models.py), the encodings (domain/codecs.py), links (domain/link.py)."""

import pytest

from pulsar_mouse.domain import codecs, models
from pulsar_mouse.domain.errors import BadReply
from pulsar_mouse.domain.link import Link, identify
from pulsar_mouse.domain.models import DongleKind, LiftOffKind


def test_eleven_models_with_unique_pids():
    assert len(models.MOUSE_MODELS) == 11 and len(models.MODELS) == 11


def test_model_rows():
    x2h = models.mouse_model(0x3403)
    assert (x2h.name, x2h.short_name, x2h.dpi_max, x2h.dpi_step, x2h.has_battery) == (
        "Pulsar X2H V3",
        "X2H V3",
        32000,
        10,
        True,
    )
    assert x2h.lift_off is LiftOffKind.TENTHS and not x2h.tested
    wired = models.mouse_model(0x1401)
    assert (wired.dpi_max, wired.dpi_step, wired.has_battery, wired.lift_off) == (26000, 50, False, LiftOffKind.MM)


def test_only_the_xlite_v4_is_tested_upstream():
    assert [m.pid for m in models.MOUSE_MODELS if m.tested] == [0x3401]


def test_step_and_lift_off_follow_the_dpi_range():
    for m in models.MOUSE_MODELS:
        assert m.dpi_step == (10 if m.dpi_max >= 30000 else 50)
        assert m.lift_off is (LiftOffKind.TENTHS if m.dpi_max >= 30000 else LiftOffKind.MM)


def test_wired_only_models_have_no_battery():
    assert [m.pid for m in models.MOUSE_MODELS if not m.has_battery] == [0x1401, 0x1402, 0x1403, 0x1404]


def test_button_sets():
    assert models.mouse_model(0x3404).button_ids == (1, 2, 3, 4, 5, 6, 7, 0x0B)
    assert models.mouse_model(0x1404).button_ids == (1, 2, 3, 4, 5, 6, 7, 0x0B)
    assert models.mouse_model(0x3401).button_ids == (1, 2, 3, 4, 5, 0x0B)


def test_other_pulsar_pids_are_not_models_and_never_opened():
    assert models.mouse_model(0x3414) is None and models.mouse_model(0x5402) is None
    assert models.MATCH_PIDS == (
        0x1401,
        0x1402,
        0x1403,
        0x1404,
        0x3401,
        0x3402,
        0x3403,
        0x3404,
        0x3409,
        0x3410,
        0x3413,
        0x5402,
        0x5403,
        0x5404,
    )
    assert not {0x3414, 0x3415, 0x3501, 0x5406, 0x5501, 0x7501, 0x9601} & set(models.MATCH_PIDS)


def test_dongle_kinds():
    assert models.dongle_kind(0x5402) is DongleKind.K1
    assert models.dongle_kind(0x5403) is DongleKind.K8_LED and DongleKind.K8_LED.has_status_led
    assert models.dongle_kind(0x5404) is DongleKind.K8 and not DongleKind.K8.has_status_led
    assert models.dongle_kind(0x3401) is None
    assert DongleKind.K1.label == "1K dongle" and DongleKind.K8.label == "8K dongle"


def test_polling_rates_per_connection():
    assert [hz for hz, _ in models.polling_rates(None)] == [125, 250, 500, 1000]
    assert [hz for hz, _ in models.polling_rates(DongleKind.K1)] == [125, 250, 500, 1000]
    assert [code for _, code in models.polling_rates(DongleKind.K8_LED)] == [1, 2, 4, 8, 0x10, 0x20, 0x40]
    assert len(models.polling_rates(DongleKind.K8)) == 7
    assert codecs.polling_hz(0x08) == 1000 and codecs.polling_hz(0x03) is None


def test_clamp_dpi():
    assert codecs.clamp_dpi(32004, 32000, 10) == 32000
    assert codecs.clamp_dpi(1234, 32000, 10) == 1230 and codecs.clamp_dpi(1235, 32000, 10) == 1240
    assert codecs.clamp_dpi(26030, 26000, 50) == 26000
    assert codecs.clamp_dpi(124, 26000, 50) == 100 and codecs.clamp_dpi(125, 26000, 50) == 150
    assert codecs.clamp_dpi(10, 32000, 10) == 50


def test_lift_off_encoding():
    assert codecs.encode_lift_off(7, LiftOffKind.TENTHS) == (0x02, 7)
    assert codecs.encode_lift_off(20, LiftOffKind.TENTHS) == (0x02, 20)
    assert codecs.encode_lift_off(15, LiftOffKind.TENTHS) is None
    assert codecs.encode_lift_off(10, LiftOffKind.MM) == (0x01, 0x00)
    assert codecs.encode_lift_off(20, LiftOffKind.MM) == (0x01, 0x01)
    assert codecs.encode_lift_off(7, LiftOffKind.MM) is None
    assert models.lift_off_choices(LiftOffKind.TENTHS) == (7, 10, 20)
    assert models.lift_off_choices(LiftOffKind.MM) == (10, 20)


def test_lift_off_decoding():
    assert codecs.decode_lift_off(2, 7, LiftOffKind.TENTHS) == 7
    assert codecs.decode_lift_off(2, 7, LiftOffKind.MM) is None
    # a millimetre mouse's 1 mm answer is not a value on a tenths mouse: unknown, never taken for 1 mm
    assert codecs.decode_lift_off(0, 0, LiftOffKind.MM) == 10
    assert codecs.decode_lift_off(0, 0, LiftOffKind.TENTHS) is None
    assert codecs.decode_lift_off(1, 0, LiftOffKind.MM) == 20


def test_lift_off_verified_against_the_raw_answer():
    t, mm = LiftOffKind.TENTHS, LiftOffKind.MM
    assert codecs.lift_off_verified((2, 10), 10, t)
    assert not codecs.lift_off_verified((1, 10), 10, t)
    assert not codecs.lift_off_verified((0, 0), 10, t)
    assert not codecs.lift_off_verified((2, 20), 10, t)
    assert codecs.lift_off_verified((0, 0), 10, mm) and codecs.lift_off_verified((1, 0), 20, mm)
    assert not codecs.lift_off_verified((1, 0), 10, mm) and not codecs.lift_off_verified((7, 0), 10, mm)
    assert not codecs.lift_off_verified((2, 10), 7, t)


def test_debounce_choices():
    assert 20 in models.mouse_model(0x3401).debounce_choices
    x2 = models.mouse_model(0x3402)
    assert max(x2.debounce_choices) == 15 and x2.debounce_max == 15


def test_identify_cable_and_dongle():
    cable = identify(0x1401, 0x9999)
    assert cable.wired and cable.mouse_pid == 0x1401 and cable.model.pid == 0x1401 and not cable.has_battery
    assert cable.connection == "cable"
    x2a = identify(0x5403, 0x3404)
    assert not x2a.wired and x2a.dongle is DongleKind.K8_LED and x2a.model.pid == 0x3404
    assert x2a.has_status_led and len(x2a.polling_rates) == 7 and x2a.connection == "8K dongle"
    unpaired = identify(0x5402, 0)
    assert unpaired.model is None and not unpaired.can_write
    assert identify(0x5402, 0x3414).model is None


@pytest.mark.parametrize(
    "link, battery, led",
    [
        (Link(0x5402, 0x3401), True, False),
        (Link(0x5403, 0x3401), True, True),
        (Link(0x5404, 0x3413), True, False),
        (Link(0x1404, 0x1404), False, False),
    ],
)
def test_link_capabilities(link, battery, led):
    assert link.has_battery is battery and link.has_status_led is led


def test_unknown_mouse_defaults():
    link = Link(0x5402, 0x3414)
    assert link.dpi_max == 32000 and link.dpi_step == 10 and link.lift_off_kind is LiftOffKind.TENTHS
    assert link.button_ids == (1, 2, 3, 4, 5, 0x0B) and link.has_battery


def test_unknown_mouse_dpi_and_lift_off_defaults():
    assert Link(0x5402, 0).dpi_min == 50 and Link(0x5402, 0x3403).dpi_min == 50
    assert Link(0x1401, 0x1401).dpi_max == 26000 and Link(0x1401, 0x1401).dpi_step == 50


def test_wired_lift_off_kind_and_polling_choices():
    assert Link(0x1401, 0x1401).lift_off_kind is LiftOffKind.MM
    assert Link(0x5404, 0x3401).polling_hz_choices[-1] == 8000
    assert Link(0x1401, 0x1401).polling_hz_choices == (125, 250, 500, 1000)


def test_dpi_table_parsing_clamps_and_flags_the_active_step():
    data = [9, 2, 1, 0x90, 0x01, 0x90, 0x01, 2, 0x20, 0x03, 0x58, 0x02]
    assert codecs.parse_dpi_table(data) == (2, [400, 800], [400, 600], True)
    assert codecs.parse_dpi_table([1] + data[1:])[3] is False
    assert codecs.parse_dpi_table([0] + data[1:])[:1] == (1,)


@pytest.mark.parametrize("count", [0, 7])
def test_bad_step_count(count):
    with pytest.raises(BadReply):
        codecs.parse_dpi_table([1, count] + [0] * 30)


def test_dpi_table_payload_round_trip():
    payload = codecs.build_dpi_table(2, [400, 800], [400, 600])
    assert payload == [2, 2, 1, 0x90, 1, 0x90, 1, 2, 0x20, 3, 0x58, 2]
    assert codecs.parse_dpi_table(payload + [0] * 20) == (2, [400, 800], [400, 600], False)
    with pytest.raises(ValueError):
        codecs.build_dpi_table(1, [400], [400, 800])


def test_model_choices_and_buttons_of_every_kind():
    xlite = models.mouse_model(0x3401)
    assert xlite.lift_off_choices == (7, 10, 20) and xlite.debounce_max == 20
    assert models.mouse_model(0x1404).lift_off_choices == (10, 20)


def test_a_distance_the_kind_cannot_take_is_never_verified():
    assert not codecs.lift_off_verified((2, 15), 15, LiftOffKind.TENTHS)
    assert not codecs.lift_off_verified((0, 0), 7, LiftOffKind.MM)

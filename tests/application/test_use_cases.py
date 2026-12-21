"""The use cases (application/use_cases.py) and the Mouse service (application/mouse.py), with fake ports."""

import pytest

from pulsar_mouse.application import use_cases
from pulsar_mouse.application.mouse import Mouse
from pulsar_mouse.application.ports import NullLog
from pulsar_mouse.domain.errors import (
    DeviceNotFound,
    InvalidValue,
    MouseAsleep,
    MouseChanged,
    NoAnswer,
    NoDongle,
    NotSupported,
    VerifyFailed,
)
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.writes import Write
from tests.application.fakes import FakeDevice, FakeGateway
from tests.factories import make_device, make_settings


@pytest.fixture
def one():
    device = FakeDevice()
    return FakeGateway(device), device


def test_list_devices_numbers_identical_names():
    g = FakeGateway(FakeDevice(make_device(address=b"a")), FakeDevice(make_device(address=b"b")))
    listed = use_cases.list_devices(g)
    assert [d.name for d in listed] == ["X2H V3 (1K dongle) #1", "X2H V3 (1K dongle) #2"]
    assert listed[0].aliases == () and listed[0].id != listed[1].id


def test_find_device(one):
    g, device = one
    assert use_cases.find_device(g) == device.info
    assert use_cases.find_device(g, device.info.id) == device.info
    with pytest.raises(DeviceNotFound):
        use_cases.find_device(g, "5403-3409-pdeadbeef00")
    with pytest.raises(NoDongle):
        use_cases.find_device(FakeGateway())


def test_read_settings_battery_firmware(one):
    g, device = one
    assert use_cases.read_settings(g, device.info).dpi == 800
    assert use_cases.read_settings(g, device.info, profile=3).profile == 3
    assert use_cases.read_battery(g, device.info).percent == 64
    assert use_cases.read_firmware(g, device.info) == b"\x12\x10\x00\x00"
    with pytest.raises(InvalidValue):
        use_cases.read_settings(g, device.info, profile=7)


def test_read_and_change_by_device_setting(one):
    g, device = one
    reading = use_cases.read_device(g, "")
    assert reading.device == device.info and reading.settings.dpi == 800
    reading = use_cases.change_device(g, device.info.id, "polling", 500)
    assert reading.settings.polling_hz == 500


def test_change_writes_reads_back_and_verifies(one):
    g, device = one
    s = use_cases.change_setting(g, device.info, "polling", 250)
    assert s.polling_hz == 250 and device.writes == [Write(0x01, 0x09, 0x02, 0, (0x02,))]


def test_nothing_is_written_when_the_mouse_has_the_value(one):
    g, device = one
    assert use_cases.change_setting(g, device.info, "polling", 1000).polling_hz == 1000
    assert device.writes == []


def test_static_checks_come_before_the_device(one):
    g, device = one
    device.asleep = True
    with pytest.raises(InvalidValue):
        use_cases.change_setting(g, device.info, "led_effect", 3)
    assert device.sessions == 0


def test_another_mouse_answering_is_not_written(one):
    g, device = one
    device.answering = 0x3401
    with pytest.raises(MouseChanged):
        use_cases.change_setting(g, device.info, "polling", 500)
    assert device.writes == []


def test_unknown_mouse_is_never_written():
    unknown = Link(0x5402, 0x3414)
    device = FakeDevice(make_device(unknown))
    with pytest.raises(NotSupported):
        use_cases.change_setting(FakeGateway(device), device.info, "step", 1)
    assert device.writes == []


def test_a_profile_past_the_count(one):
    g, device = one
    device.settings = make_settings(profile_count=4)
    with pytest.raises(InvalidValue):
        use_cases.change_setting(g, device.info, "step", 1, profile=5)


def test_a_refused_value_fails_verification(one):
    g, device = one
    device.ignore.add((0x01, 0x09))
    with pytest.raises(VerifyFailed, match="polling rate 500 Hz"):
        use_cases.change_setting(g, device.info, "polling", 500)


def test_a_busy_mouse_is_read_back_again(one):
    g, device = one
    device.busy_after_write = 3
    assert use_cases.change_setting(g, device.info, "step", 4).active_step == 4
    assert device.waited == 3


def test_busy_reads_are_retried_only_so_often(one):
    g, device = one
    device.busy_after_write = use_cases.BUSY_RETRIES + 5
    with pytest.raises(MouseAsleep):
        use_cases.change_setting(g, device.info, "step", 3)
    assert device.waited == use_cases.BUSY_RETRIES


def test_a_read_back_without_answer_is_not_retried(one):
    g, device = one
    real_write = type(device).apply

    def write_then_go_silent(self, w):
        real_write(self, w)
        self.no_answer = True

    device.apply = write_then_go_silent.__get__(device)
    with pytest.raises(NoAnswer):
        use_cases.change_setting(g, device.info, "polling", 500)
    assert device.waited == 0


def test_led_color_paints_every_stage(one):
    g, device = one
    s = use_cases.change_setting(g, device.info, "led_color", (10, 200, 10))
    assert s.led_color == (10, 200, 10)
    assert [w.payload[0] for w in device.writes] == [1, 2, 3, 4]
    assert all(device.colors[n] == (10, 200, 10) for n in range(1, 5))


def test_led_color_already_there(one):
    g, device = one
    device.colors = {n: (1, 2, 3) for n in range(1, 5)}
    device.settings = make_settings(led_color=(1, 2, 3))
    use_cases.change_setting(g, device.info, "led_color", (1, 2, 3))
    assert device.writes == []


def test_led_color_repaints_the_stages_that_did_not_take(one):
    g, device = one
    real = device.apply
    dropped = []

    def drop_stage_3_once(w):
        if w.payload[0] == 3 and not dropped:
            dropped.append(w)
            return
        real(w)

    device.apply = drop_stage_3_once
    use_cases.change_setting(g, device.info, "led_color", (9, 9, 9))
    assert [w.payload[0] for w in device.writes] == [1, 2, 3, 4, 3]


def test_led_color_gives_up(one):
    g, device = one
    device.ignore.add((0x05, 0x05))
    with pytest.raises(VerifyFailed, match="DPI steps"):
        use_cases.change_setting(g, device.info, "led_color", (1, 2, 3))
    assert len(device.writes) == 8


def test_led_color_read_back_disagrees(one):
    g, device = one
    real = device.apply

    def stage_1_reads_back_wrong(w):
        real(w)
        device.settings = make_settings(led_color=(0, 0, 0))

    device.apply = stage_1_reads_back_wrong
    with pytest.raises(VerifyFailed, match="LED colour"):
        use_cases.change_setting(g, device.info, "led_color", (1, 2, 3))


# --- the Mouse service ---


@pytest.mark.parametrize(
    "call, check",
    [
        (lambda m: m.set_active_step(1), lambda s: s.active_step == 1),
        (lambda m: m.set_active_step(1, profile=2), lambda s: s.active_step == 1 and s.profile == 2),
        (lambda m: m.set_active_profile(3), lambda s: s.active_profile == 3),
        (lambda m: m.set_dpi(1000), lambda s: s.dpi == 1000),
        (lambda m: m.set_dpi(6400, step=4), lambda s: s.steps[3] == 6400),
        (lambda m: m.set_dpi_steps([400, 800], active=1), lambda s: s.steps == (400, 800) and s.active_step == 1),
        (lambda m: m.set_polling_rate(125), lambda s: s.polling_hz == 125),
        (lambda m: m.set_lift_off(2), lambda s: s.lift_off_mm == 2.0),
        (lambda m: m.set_angle_snap(True), lambda s: s.angle_snap),
        (lambda m: m.set_ripple(True), lambda s: s.ripple),
        (lambda m: m.set_motion_sync(True), lambda s: s.motion_sync),
        (lambda m: m.set_debounce(10), lambda s: s.debounce_ms == 10),
        (lambda m: m.set_sleep_timer(120), lambda s: s.sleep_seconds == 120),
        (lambda m: m.set_low_power(20), lambda s: s.low_power == 20),
        (lambda m: m.set_led_effect(2, speed=30), lambda s: s.led_effect == 2 and s.led_speed == 30),
        (lambda m: m.set_led_brightness(7), lambda s: s.led_brightness == 7),
        (lambda m: m.set_led_color((5, 6, 7)), lambda s: s.led_color == (5, 6, 7)),
        (lambda m: m.apply("debounce", 2), lambda s: s.debounce_ms == 2),
    ],
)
def test_mouse_setters(one, call, check):
    g, device = one
    assert check(call(Mouse(device.info, g)))


def test_mouse_dongle_led_and_reads():
    led = FakeDevice(make_device(Link(0x5403, 0x3401)), make_settings(Link(0x5403, 0x3401), dongle_led=1))
    m = Mouse(led.info, FakeGateway(led))
    assert m.set_dongle_led(2).dongle_led == 2
    assert (m.id, m.link, m.model.short_name) == (led.info.id, led.info.link, "Xlite v4")
    assert m.read_settings().dongle_led == 2 and m.read_battery().percent == 64 and len(m.read_firmware()) == 4


def test_null_log_drops_everything():
    log = NullLog()
    log.info("a")
    log.warning("b")
    log.error("c")

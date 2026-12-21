"""The request / answer loop (adapters/hid/transport.py) and the register reads (registers.py), on the simulator."""

import pytest

from pulsar_mouse.adapters.hid import registers
from pulsar_mouse.adapters.hid.transport import Transport, frame
from pulsar_mouse.adapters.simulator import SimulatedBus, SimulatedCable, SimulatedDongle, SimulatedMouse
from pulsar_mouse.domain.errors import BadReply, MouseAsleep, NoAnswer, NotSupported
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.settings import Battery


def transport(device, link=None, **timing):
    bus = SimulatedBus(device)
    t = {**SimulatedBus.timing, **timing}
    return Transport(bus.open(device.path), link or Link(device.link_pid, device.mouse.pid), **t)


def test_read_frame_layout_and_checksum():
    f = frame(0x08, 0x81, 0x01)
    assert len(f) == 64 and f[1:4] == [0x08, 0x81, 0x01]
    assert f[62] | f[63] << 8 == 0x08 + 0x81 + 0x01


def test_write_frame_carries_profile_and_payload():
    f = frame(0x05, 0x01, 0x02, profile=1, payload=[3])
    assert (f[1], f[2], f[3], f[6], f[7]) == (0x05, 0x01, 0x02, 1, 3)


def test_waiting_answers_are_polled_through():
    dongle = SimulatedDongle(SimulatedMouse())
    dongle.waits = 3
    t = transport(dongle)
    assert t.read(0x08, 0x01, 0x01)[6] == 64


def test_no_radio_link_is_asleep():
    t = transport(SimulatedDongle(SimulatedMouse(asleep=True)))
    with pytest.raises(MouseAsleep):
        t.read(0x08, 0x01, 0x01)


def test_no_answer_times_out():
    dongle = SimulatedDongle(SimulatedMouse())
    dongle.drop = 99
    t = transport(dongle, timeout=0.05)
    with pytest.raises(NoAnswer):
        t.read(0x08, 0x01, 0x01)


def test_a_dropped_request_is_sent_again():
    dongle = SimulatedDongle(SimulatedMouse())
    t = transport(dongle)
    t.read(0x01, 0x09, 0x02)  # leaves a finished answer of another request in the reply register
    dongle.drop = 1
    assert t.read(0x08, 0x01, 0x01)[6] == 64
    assert [f[1:3] for f in dongle.sent[-2:]] == [[0x08, 0x81], [0x08, 0x81]]


def test_accept_picks_the_echoed_answer():
    mouse = SimulatedMouse()
    mouse.profiles[1].colors[2] = (1, 2, 3)
    t = transport(SimulatedDongle(mouse))
    assert registers.read_led_color(t, 1, 2) == (1, 2, 3)


def test_writes_pass_the_gate_first():
    dongle = SimulatedDongle(SimulatedMouse())
    t = transport(dongle)
    with pytest.raises(NotSupported):
        t.write(0x01, 0x0C, 0x01)  # factory reset
    with pytest.raises(NotSupported):
        t.write(0x01, 0x09, 0x02, payload=[0x40])  # 8000 Hz on the 1K dongle
    assert dongle.sent == [] and dongle.writes == []


def test_a_write_is_never_sent_as_a_read():
    t = transport(SimulatedDongle(SimulatedMouse()))
    t.write(0x07, 0x84, 0x02, payload=[1])  # bit 7 stripped: the angle snapping write
    assert t.read(0x07, 0x04, 0x02)[7] == 1


def test_the_request_after_a_write_waits_for_the_gap():
    dongle = SimulatedDongle(SimulatedMouse())
    t = transport(dongle, write_gap=0.03)
    t.write(0x07, 0x04, 0x02, payload=[1])
    t.read(0x07, 0x04, 0x02)
    assert dongle.sent_at[-1] - dongle.sent_at[-2] >= 0.029


def test_mouse_pid_and_identity():
    dongle = SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    t = transport(dongle)
    assert registers.read_mouse_pid(t) == 0x3401
    assert registers.read_identity(t, 0x5403) == Link(0x5403, 0x3401)
    cable = SimulatedCable(SimulatedMouse(0x1402))
    assert registers.read_identity(transport(cable), 0x1402) == Link(0x1402, 0x1402)


def test_an_unpaired_dongle_is_asked_three_times():
    dongle = SimulatedDongle(None)
    t = transport(dongle, link=Link(0x5402, 0))
    assert registers.read_identity(t, 0x5402) == Link(0x5402, 0)
    assert len(dongle.sent) == 3


def test_battery_and_charging():
    t = transport(SimulatedDongle(SimulatedMouse(battery=105, charging=True)))
    assert registers.read_battery(t) == Battery(100, True)


def test_wired_only_model_reads_no_battery():
    cable = SimulatedCable(SimulatedMouse(0x1403))
    t = transport(cable)
    assert registers.read_battery(t) == Battery(None, False)
    assert cable.sent == []


@pytest.mark.parametrize("at", [6, 7])
def test_active_profile_at_either_byte(at):
    t = transport(SimulatedDongle(SimulatedMouse(profile=3, profile_at=at)))
    assert registers.read_active_profile(t) == 3


def test_profile_count():
    assert registers.read_profile_count(transport(SimulatedDongle(SimulatedMouse(profile_count=4)))) == 4


def test_firmware_bytes():
    t = transport(SimulatedDongle(SimulatedMouse(firmware=(0x12, 0x10, 0, 1))))
    assert registers.read_firmware(t) == bytes([0x12, 0x10, 0, 1])


def test_read_settings_of_a_wireless_mouse():
    mouse = SimulatedMouse(
        battery=14,
        charging=True,
        steps=(400, 800, 1600),
        active=1,
        lift_off=7,
        polling=0x04,
        angle_snap=True,
        ripple=True,
        motion_sync=True,
        debounce=5,
        sleep_seconds=120,
        low_power=15,
    )
    mouse.profiles[1].led_effect, mouse.profiles[1].led_brightness, mouse.profiles[1].led_speed = 2, 200, 40
    mouse.profiles[1].colors[1] = (10, 10, 220)
    dongle = SimulatedDongle(mouse)
    s = registers.read_settings(transport(dongle))
    assert (s.battery, s.charging, s.profile, s.active_profile, s.profile_count) == (14, True, 1, 1, 6)
    assert (s.steps, s.steps_y, s.active_step, s.dpi) == ((400, 800, 1600), (400, 800, 1600), 1, 400)
    assert (s.lift_off_tenths, s.lift_off_mm, s.lift_off_raw) == (7, 0.7, (2, 7))
    assert (s.polling_code, s.polling_hz) == (0x04, 500)
    assert (s.angle_snap, s.ripple, s.motion_sync, s.debounce_ms) == (True, True, True, 5)
    assert (s.sleep_seconds, s.low_power, s.dongle_led) == (120, 15, None)
    assert (s.led_effect, s.led_brightness, s.led_speed, s.led_color) == (2, 200, 40, (10, 10, 220))
    assert s.model.short_name == "X2H V3"
    assert all(f[2] & 0x80 for f in dongle.sent), "reading sends only read requests"
    assert not any(f[1:3] == [0x08, 0x89] for f in dongle.sent), "no status LED read on a 1K dongle"


def test_read_settings_of_another_profile():
    mouse = SimulatedMouse()
    mouse.profiles[3].steps = [(1000, 1000), (2000, 2000)]
    s = registers.read_settings(transport(SimulatedDongle(mouse)), profile=3)
    assert (s.profile, s.active_profile, s.steps) == (3, 1, (1000, 2000))


def test_read_settings_of_a_wired_only_mouse():
    cable = SimulatedCable(SimulatedMouse(0x1404, lift_off=20))
    s = registers.read_settings(transport(cable))
    assert (s.battery, s.sleep_seconds, s.low_power) == (None, None, None)
    assert (s.lift_off_tenths, s.lift_off_raw) == (20, (1, 0))
    assert not any(f[1] == 0x08 for f in cable.sent)


def test_status_led_read_behind_the_5403():
    dongle = SimulatedDongle(SimulatedMouse(0x3401, profile=2), link_pid=0x5403)
    dongle.leds[2] = 2
    s = registers.read_settings(transport(dongle))
    assert s.dongle_led == 2
    led = [f for f in dongle.sent if f[1:3] == [0x08, 0x89]]
    assert led and led[0][6] == 2  # asked under the mouse's active profile


def test_a_bad_active_profile_is_a_bad_reply():
    t = transport(SimulatedDongle(SimulatedMouse(profile=1)))
    t.dev.device.mouse.profile = 9
    with pytest.raises(BadReply):
        registers.read_active_profile(t)


def test_only_64_byte_frames_are_sent():
    dongle = SimulatedDongle(SimulatedMouse())
    with pytest.raises(NotSupported):
        transport(dongle).transact([0] * 17)
    assert dongle.sent == []


def test_a_short_reply_is_not_an_answer():
    class Short:
        def __init__(self):
            self.n = 0

        def send_feature_report(self, data):
            return len(data)

        def get_feature_report(self, report_id, length):
            self.n += 1
            return [0] * 10

    t = Transport(Short(), Link(0x5402, 0x3403), timeout=0.02, poll=0)
    with pytest.raises(NoAnswer):
        t.read(0x08, 0x01, 0x01)


def test_a_64_byte_reply_without_report_id_is_read_too():
    class NoReportId:
        def send_feature_report(self, data):
            self.req = list(data[1:])
            return len(data)

        def get_feature_report(self, report_id, length):
            r = [0] * 64
            r[0], r[1], r[2], r[6] = 0x01, self.req[1], self.req[2], 77
            return r

    t = Transport(NoReportId(), Link(0x5402, 0x3403), poll=0)
    assert t.read(0x08, 0x01, 0x01)[6] == 77


def test_the_waiting_status_keeps_polling_until_the_timeout():
    dongle = SimulatedDongle(SimulatedMouse())
    dongle.waits = 10**6
    with pytest.raises(NoAnswer):
        transport(dongle, timeout=0.02).read(0x08, 0x01, 0x01)


def test_a_missed_charging_answer_counts_as_not_charging():
    mouse = SimulatedMouse(charging=True)
    dongle = SimulatedDongle(mouse)
    t = transport(dongle)
    real = dongle.send_feature_report

    def asleep_for_charging(data):
        n = real(data)
        if data[2:4] == [0x08, 0x83]:
            dongle._reply[0] = 0x05
        return n

    dongle.send_feature_report = asleep_for_charging
    assert registers.read_battery(t) == Battery(64, False)


def test_a_missed_status_led_answer_is_a_gap():
    dongle = SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    t = transport(dongle)
    real = dongle.send_feature_report

    def asleep_for_led(data):
        n = real(data)
        if data[2:4] == [0x08, 0x89]:
            dongle._reply[0] = 0x05
        return n

    dongle.send_feature_report = asleep_for_led
    assert registers.read_settings(t).dongle_led is None


def test_an_odd_profile_list_counts_as_five():
    mouse = SimulatedMouse(profile_count=3)
    dongle = SimulatedDongle(mouse)
    t = transport(dongle)
    real = dongle.send_feature_report

    def odd_list(data):
        n = real(data)
        if data[2:4] == [0x02, 0x82]:
            dongle._reply[8] = 9  # ids not 1..n
        return n

    dongle.send_feature_report = odd_list
    assert registers.read_profile_count(t) == 5


def test_an_unpaired_dongle_that_also_stops_answering():
    dongle = SimulatedDongle(None)
    t = transport(dongle, link=Link(0x5402, 0))
    calls = []
    real = dongle.send_feature_report

    def second_read_asleep(data):
        n = real(data)
        calls.append(1)
        if len(calls) == 2:
            dongle._reply[0] = 0x05
        return n

    dongle.send_feature_report = second_read_asleep
    assert registers.read_identity(t, 0x5402) == Link(0x5402, 0)


def test_the_write_gap_is_timed_with_a_fine_clock(monkeypatch):
    """time.monotonic() ticks every ~15.6 ms on Windows: a tick between the write and the next request must not
    make the gap look elapsed. The gap is timed with time.perf_counter()."""
    import pulsar_mouse.adapters.hid.transport as transport_module

    real = transport_module.time.monotonic
    jumps = []

    def coarse():
        return real() + (0.03 if jumps else 0.0)  # a clock that jumped one tick ahead after the write

    monkeypatch.setattr(transport_module.time, "monotonic", coarse)
    dongle = SimulatedDongle(SimulatedMouse())
    t = transport(dongle, write_gap=0.03)
    t.write(0x07, 0x04, 0x02, payload=[1])
    jumps.append(True)
    t.read(0x07, 0x04, 0x02)
    assert dongle.sent_at[-1] - dongle.sent_at[-2] >= 0.029

"""The simulator (adapters/simulator) itself: it refuses what real hardware would not take, so tests catch it."""

import pytest

from pulsar_mouse.adapters.hid.transport import frame
from pulsar_mouse.adapters.simulator import (
    SimulatedBus,
    SimulatedCable,
    SimulatedDongle,
    SimulatedMouse,
    multi_bus,
    shared_bus,
)


def send(device, *args, **kwargs):
    f = frame(*args, **kwargs)
    device.send_feature_report([0] + f)
    return device.get_feature_report(0, 65)[1:]


@pytest.fixture
def dongle():
    return SimulatedDongle(SimulatedMouse())


def test_frames_must_be_64_bytes_with_a_zero_report_id_and_a_checksum(dongle):
    with pytest.raises(OSError):
        dongle.send_feature_report([0] * 17)
    with pytest.raises(OSError):
        dongle.send_feature_report([1] + frame(0x08, 0x81, 0x01))
    bad = frame(0x08, 0x81, 0x01)
    bad[62] ^= 1
    with pytest.raises(OSError, match="checksum"):
        dongle.send_feature_report([0] + bad)
    with pytest.raises(OSError):
        dongle.get_feature_report(1, 65)


@pytest.mark.parametrize(
    "args, kwargs",
    [
        ((0x01, 0x8C, 0x01), {}),  # a register the protocol does not define
        ((0x01, 0x0C, 0x01), {}),  # factory reset
        ((0x04, 0x01, 0x06), {"profile": 1, "payload": [4, 1, 4, 0, 0]}),  # buttons
        ((0x01, 0x09, 0x02), {"payload": [0x03]}),  # no such polling code
        ((0x02, 0x06, 0x01), {"profile": 9}),  # no such profile
        ((0x05, 0x01, 0x02), {"profile": 1, "payload": [9]}),  # no such step
        ((0x05, 0x04, 0x20), {"profile": 1, "payload": [1, 1, 1, 0x90, 1, 0x90, 1]}),  # wrong sub
        ((0x05, 0x04, 0x21), {"profile": 1, "payload": [1, 7]}),  # bad count
        ((0x05, 0x04, 0x21), {"profile": 1, "payload": [1, 1, 0, 0x90, 1, 0x90, 1]}),  # entries from 0
        ((0x05, 0x05, 0x05), {"profile": 1, "payload": [7, 1, 2, 3]}),  # no such stage
        ((0x07, 0x02, 0x03), {"profile": 1, "payload": [0x01, 0x01]}),  # a millimetre encoding on a tenths mouse
        ((0x07, 0x04, 0x02), {"payload": [2]}),  # a switch takes 0 or 1
        ((0x04, 0x03, 0x03), {"payload": [21]}),  # debounce over 20 ms
        ((0x08, 0x09, 0x02), {"profile": 1, "payload": [1]}),  # no status LED on a 1K dongle
        ((0x08, 0x89, 0x02), {"profile": 1}),
        ((0x03, 0x04, 0x0F), {"profile": 1, "payload": [0x02, 1]}),  # bad effect block
        ((0x03, 0x04, 0x0F), {"profile": 1, "payload": [0x01, 3]}),
        ((0x03, 0x03, 0x03), {"profile": 1, "payload": [0x02, 1]}),  # bad brightness frame
        ((0x05, 0x84, 0x15), {"profile": 9}),  # the table of a profile that does not exist
    ],
)
def test_requests_the_protocol_does_not_define_raise(dongle, args, kwargs):
    with pytest.raises(OSError):
        send(dongle, *args, **kwargs)


def test_a_wired_only_mouse_has_no_battery_registers():
    cable = SimulatedCable(SimulatedMouse(0x1401))
    for args in ((0x08, 0x81, 0x01), (0x08, 0x83, 0x01), (0x08, 0x85, 0x03), (0x08, 0x88, 0x02)):
        with pytest.raises(OSError):
            send(cable, *args)
    for args, payload in (((0x08, 0x05, 0x03), [60, 0]), ((0x08, 0x08, 0x02), [10])):
        with pytest.raises(OSError):
            send(cable, *args, payload=payload)


def test_a_millimetre_mouse_takes_its_encoding():
    mouse = SimulatedMouse(0x1404, lift_off=10)
    cable = SimulatedCable(mouse)
    send(cable, 0x07, 0x02, 0x03, profile=1, payload=[0x01, 0x01])
    assert mouse.lift_off == 20 and send(cable, 0x07, 0x82, 0x03, profile=1)[7] == 1
    mouse.profiles[1].lod = (5, 0)
    assert mouse.lift_off is None


def test_an_unknown_tenths_answer_is_none():
    mouse = SimulatedMouse()
    mouse.profiles[1].lod = (1, 10)
    assert mouse.lift_off is None


def test_ignored_writes_are_answered_but_not_taken(dongle):
    mouse = dongle.mouse
    mouse.ignore = {
        (0x01, 0x09), (0x02, 0x06), (0x05, 0x01), (0x05, 0x04), (0x05, 0x05), (0x07, 0x02), (0x07, 0x04),
        (0x04, 0x03), (0x08, 0x05), (0x08, 0x08), (0x03, 0x04), (0x03, 0x03),
    }  # fmt: skip
    before = (mouse.polling, mouse.profile, mouse.active, mouse.steps, mouse.lift_off, mouse.angle_snap)
    send(dongle, 0x01, 0x09, 0x02, payload=[0x01])
    send(dongle, 0x02, 0x06, 0x01, profile=2)
    send(dongle, 0x05, 0x01, 0x02, profile=1, payload=[1])
    send(dongle, 0x05, 0x04, 0x21, profile=1, payload=[1, 1, 1, 0x90, 1, 0x90, 1])
    send(dongle, 0x05, 0x05, 0x05, profile=1, payload=[1, 1, 2, 3])
    send(dongle, 0x07, 0x02, 0x03, profile=1, payload=[0x02, 7])
    send(dongle, 0x07, 0x04, 0x02, payload=[1])
    send(dongle, 0x04, 0x03, 0x03, payload=[9])
    send(dongle, 0x08, 0x05, 0x03, payload=[90, 0])
    send(dongle, 0x08, 0x08, 0x02, payload=[30])
    send(dongle, 0x03, 0x04, 0x0F, profile=1, payload=[0x01, 2, 0, 0, 9])
    send(dongle, 0x03, 0x03, 0x03, profile=1, payload=[0x01, 9])
    assert (mouse.polling, mouse.profile, mouse.active, mouse.steps, mouse.lift_off, mouse.angle_snap) == before
    assert (mouse.debounce, mouse.sleep_seconds, mouse.low_power) == (3, 60, 10)
    assert len(dongle.writes) == 12


def test_the_status_led_behind_a_5403():
    dongle = SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    assert send(dongle, 0x08, 0x89, 0x02, profile=1)[7] == 1
    send(dongle, 0x08, 0x09, 0x02, profile=1, payload=[2])
    assert dongle.leds == {1: 2} and dongle.writes_to(0x08, 0x09) == [[2] + [0] * 12]
    dongle.mouse.ignore.add((0x08, 0x09))
    send(dongle, 0x08, 0x09, 0x02, profile=1, payload=[1])
    assert dongle.leds == {1: 2}


def test_a_busy_mouse_answers_no_link_after_a_write(dongle):
    dongle.mouse.busy_after_write = 1
    send(dongle, 0x07, 0x04, 0x02, payload=[1])
    assert send(dongle, 0x07, 0x84, 0x02)[0] == 0x05
    assert send(dongle, 0x07, 0x84, 0x02)[0] == 0x01


def test_steps_shortcut(dongle):
    dongle.mouse.steps = [100, 200]
    assert dongle.mouse.current.steps == [(100, 100), (200, 200)]


def test_only_dongle_pids_make_dongles():
    with pytest.raises(ValueError):
        SimulatedDongle(SimulatedMouse(), link_pid=0x3403)


def test_handles_and_the_bus():
    mouse = SimulatedMouse(0x3402)
    dongle, cable = SimulatedDongle(mouse, link_pid=0x5404), SimulatedCable(mouse)
    bus = SimulatedBus(dongle)
    bus.plug(cable)
    assert mouse.cabled and bus.mouse is mouse and bus.dongle is dongle
    assert [e["interface_number"] for e in bus.enumerate()] == [0, 1, 2, 3, 0, 1, 2, 3]
    h = bus.open(dongle.paths[2])
    with pytest.raises(OSError, match="interface 2"):
        h.send_feature_report([0] + frame(0x08, 0x81, 0x01))
    h.close()
    h.close()
    assert dongle.closed == 1
    with pytest.raises(OSError):
        h.get_feature_report(0, 65)
    with pytest.raises(OSError):
        h.send_feature_report([0] * 65)
    bus.unplug(cable)
    assert not mouse.cabled
    with pytest.raises(OSError):
        bus.open(cable.path)
    assert bus.sent == [] and bus.writes == []


def test_a_plain_device_plugged_in_is_not_a_cable():
    from pulsar_mouse.adapters.simulator import SimulatedDevice

    bus = SimulatedBus()
    bus.plug(SimulatedDevice(0x5402, None))
    bus.unplug(bus.devices[0])
    assert bus.devices == []


def test_scenarios():
    assert len(multi_bus().devices) == 5
    assert shared_bus("1") is shared_bus("yes") and shared_bus("multi") is shared_bus("multi")
    assert shared_bus("1") is not shared_bus("multi")

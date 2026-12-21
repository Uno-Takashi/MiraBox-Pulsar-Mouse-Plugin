"""The HID gateway (adapters/hid/gateway.py) on simulated devices: discovery, sessions, and every write end to end
through the library facade (`pulsar_mouse.discover`, `open_device`)."""

import pytest

from pulsar_mouse import discover, library, open_device
from pulsar_mouse.adapters.hid.gateway import HidapiBackend, HidGateway
from pulsar_mouse.adapters.simulator import SimulatedBus, SimulatedCable, SimulatedDongle, SimulatedMouse, multi_bus
from pulsar_mouse.domain import devices as device
from pulsar_mouse.domain.errors import (
    DeviceNotFound,
    InvalidValue,
    MouseAsleep,
    MouseChanged,
    NoDongle,
    NotSupported,
    VerifyFailed,
)
from pulsar_mouse.domain.gate import ALLOWED_WRITES
from pulsar_mouse.domain.settings import Battery


def only_allowed_writes(bus):
    return all((c << 8 | r) in ALLOWED_WRITES for c, r, _, _ in bus.writes)


# --- discovery -------------------------------------------------------------------------------------------


def test_one_dongle():
    bus = SimulatedBus.single()
    [d] = discover(bus)
    assert d.link.link_pid == 0x5402 and d.link.mouse_pid == 0x3403 and d.name == "X2H V3 (1K dongle)"
    assert d.id.startswith("5402-3403-p") and d.address == bus.dongle.path and d.product == "1K Dongle"
    assert [f[1:3] for f in bus.dongle.sent] == [[0x01, 0x84]], "discovery only asks who is paired"
    assert bus.dongle.opened == bus.dongle.closed == 1


def test_nothing_plugged_in():
    assert discover(SimulatedBus()) == []
    with pytest.raises(NoDongle):
        open_device("", SimulatedBus())


def test_only_interface_3_is_opened():
    bus = SimulatedBus.single()
    discover(bus)
    open_device("", bus).read_settings()
    assert bus.dongle.opened_interfaces == [3, 3, 3]  # discovery twice, then the read; interfaces 0..2 never


def test_other_vendors_pids_are_ignored():
    class Foreign(SimulatedDongle):
        def entries(self):
            return [{**e, "product_id": 0x5406} for e in super().entries()]  # a newer-line dongle

    bus = SimulatedBus(Foreign(SimulatedMouse()))
    assert discover(bus) == [] and bus.devices[0].sent == []


def test_several_devices_in_a_stable_order():
    devices = discover(multi_bus())
    assert [d.name for d in devices] == [
        "X2H V3 (1K dongle)",
        "Xlite v4 (8K dongle)",
        "X2 V3 (cable)",
        "Xlite V3 Wired (cable)",
    ]
    assert len({d.id for d in devices}) == 4


def test_two_identical_dongles_get_different_ids():
    bus = SimulatedBus(SimulatedDongle(SimulatedMouse()), SimulatedDongle(SimulatedMouse()))
    a, b = discover(bus)
    assert a.id != b.id and a.name == b.name


def test_ids_survive_a_new_discovery():
    bus = multi_bus()
    assert [d.id for d in discover(bus)] == [d.id for d in discover(bus)]


def test_serial_number_ids():
    bus = SimulatedBus(SimulatedDongle(SimulatedMouse(), serial="AB12-34"))
    assert discover(bus)[0].id == "5402-3403-sAB1234"


def test_placeholder_and_shared_serials_are_not_trusted():
    bus = SimulatedBus(SimulatedDongle(SimulatedMouse(), serial="000000"))
    assert "-p" in discover(bus)[0].id
    bus = SimulatedBus(SimulatedDongle(SimulatedMouse(), serial="X1"), SimulatedDongle(SimulatedMouse(), serial="X1"))
    a, b = discover(bus)
    assert "-p" in a.id and "-p" in b.id and a.id != b.id


def test_an_unpaired_dongle_is_listed_and_never_written():
    bus = SimulatedBus(SimulatedDongle(None, link_pid=0x5404))
    [d] = discover(bus)
    assert d.link.mouse_pid == 0 and d.name == "no mouse paired (8K dongle)"
    with pytest.raises(NotSupported):
        open_device(d.id, bus).set_polling_rate(1000)
    assert bus.writes == []


def test_unknown_mouse_is_named():
    [d] = discover(SimulatedBus.single(pid=0x3414))
    assert d.name == "unknown mouse 0x3414 (1K dongle)" and d.model is None


def test_a_dongle_that_cannot_be_opened():
    class Locked(SimulatedBus):
        def open(self, path):
            raise OSError("access denied")

    with pytest.raises(NoDongle, match="access denied"):
        discover(Locked(SimulatedDongle(SimulatedMouse())))
    # with another device that works, the locked one is just left out
    working = SimulatedDongle(SimulatedMouse(0x3401))
    locked = SimulatedDongle(SimulatedMouse())

    class OneLocked(SimulatedBus):
        def open(self, path):
            if path == locked.path:
                raise OSError("access denied")
            return super().open(path)

    assert [d.link.mouse_pid for d in discover(OneLocked(locked, working))] == [0x3401]


# --- the cabled mouse and its dongle ----------------------------------------------------------------------


def cable_and_dongle():
    mouse = SimulatedMouse(0x3402, battery=40, charging=True)
    dongle = SimulatedDongle(mouse, link_pid=0x5404)
    return SimulatedBus(dongle), dongle, mouse


def test_a_cabled_mouse_merges_with_its_dongle():
    bus, dongle, mouse = cable_and_dongle()
    [wireless] = discover(bus)
    cable = SimulatedCable(mouse)
    bus.plug(cable)
    [merged] = discover(bus)
    assert merged.id == wireless.id and merged.wired and merged.address == cable.path
    assert merged.name == "X2 V3 (cable)" and len(merged.aliases) == 1
    # read over the cable (the dongle would only say "no radio link")
    s = open_device(wireless.id, bus).read_settings()
    assert s.battery == 40 and s.charging and s.link.wired


def test_the_dongle_alone_answers_asleep_while_the_mouse_is_on_its_cable():
    bus, dongle, mouse = cable_and_dongle()
    mouse.cabled = True
    with pytest.raises(MouseAsleep):
        open_device("", bus).read_settings()


def test_the_cable_id_finds_the_mouse_on_either_connection():
    bus, dongle, mouse = cable_and_dongle()
    cable = SimulatedCable(mouse)
    alone = SimulatedBus(cable)
    cable_id = discover(alone)[0].id
    bus.plug(cable)
    assert open_device(cable_id, bus).info.address == cable.path  # by alias
    bus.unplug(cable)
    assert open_device(cable_id, bus).info.address == dongle.path  # by mouse PID
    assert open_device(cable_id, bus).read_settings().battery == 40


def test_two_dongles_with_that_mouse_are_not_merged():
    mouse = SimulatedMouse(0x3402)
    bus = SimulatedBus(
        SimulatedDongle(mouse, link_pid=0x5404),
        SimulatedDongle(SimulatedMouse(0x3402), link_pid=0x5402),
        SimulatedCable(mouse),
    )
    assert sorted(d.name for d in discover(bus)) == ["X2 V3 (1K dongle)", "X2 V3 (8K dongle)", "X2 V3 (cable)"]


# --- resolving a device setting ---------------------------------------------------------------------------


def test_resolve_empty_is_the_first_device():
    devices = discover(multi_bus())
    assert device.resolve(devices, "") is devices[0]
    assert device.resolve([], "") is None


def test_resolve_by_id_and_unknown_ids():
    devices = discover(multi_bus())
    assert device.resolve(devices, devices[2].id) is devices[2]
    assert device.resolve(devices, "nonsense") is None
    assert device.resolve(devices, "5402-9999-pdeadbeef00") is None


def test_resolve_the_same_dongle_with_another_mouse():
    bus = SimulatedBus.single()
    old = discover(bus)[0].id
    bus.dongle.mouse = SimulatedMouse(0x3401)  # paired with another mouse
    [d] = discover(bus)
    assert d.id != old and device.resolve([d], old) is d


def test_resolve_the_mouse_on_another_port_only_when_unique():
    a = SimulatedBus.single()
    old = discover(a)[0].id
    b = SimulatedBus.single()  # the same mouse, another path
    assert device.resolve(discover(b), old).link.mouse_pid == 0x3403
    two = SimulatedBus(SimulatedDongle(SimulatedMouse()), SimulatedDongle(SimulatedMouse()))
    assert device.resolve(discover(two), old) is None


def test_open_a_device_that_is_not_connected():
    with pytest.raises(DeviceNotFound):
        open_device("5403-3401-pdeadbeef00", SimulatedBus.single())


def test_simulator_env_switches_the_backend(monkeypatch):
    monkeypatch.setenv(library.SIMULATOR_ENV, "1")
    assert open_device().read_settings().model.short_name == "X2H V3"
    monkeypatch.setenv(library.SIMULATOR_ENV, "multi")
    assert len(discover()) == 4


def test_hid_missing_is_no_dongle(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_hid(name, *args, **kwargs):
        if name == "hid":
            raise ImportError("no module named hid")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_hid)
    with pytest.raises(NoDongle, match="hid library missing"):
        HidapiBackend().enumerate()


# --- reading ----------------------------------------------------------------------------------------------


def test_read_settings_battery_and_firmware():
    bus = SimulatedBus.single(battery=10, charging=True)
    mouse = open_device("", bus)
    s = mouse.read_settings()
    assert (s.battery, s.charging, s.dpi, s.polling_hz, s.lift_off_mm) == (10, True, 800, 1000, 1.0)
    assert mouse.read_battery() == Battery(10, True)
    assert mouse.read_firmware() == bytes([0x12, 0x10, 0, 0])
    assert bus.writes == [] and all(f[2] & 0x80 for f in bus.sent)
    assert bus.dongle.opened == bus.dongle.closed


def test_transfer_errors_become_no_dongle():
    bus = SimulatedBus.single()
    mouse = open_device("", bus)

    def broken(data):
        raise OSError("device removed")

    bus.dongle.send_feature_report = broken
    with pytest.raises(NoDongle):
        mouse.read_settings()
    assert bus.dongle.opened == bus.dongle.closed


def test_unplugged_after_discovery():
    bus = SimulatedBus.single()
    mouse = open_device("", bus)
    bus.unplug(bus.dongle)
    with pytest.raises(NoDongle):
        mouse.read_settings()


def test_read_another_profile_and_bad_profiles():
    mouse = open_device("", SimulatedBus.single())
    assert mouse.read_settings(profile=2).profile == 2
    with pytest.raises(InvalidValue):
        mouse.read_settings(profile=7)


# --- writing ----------------------------------------------------------------------------------------------


@pytest.fixture
def x2h():
    bus = SimulatedBus.single()
    return bus, bus.mouse, open_device("", bus)


def test_set_active_step_writes_only_the_step_register_and_reads_back(x2h):
    bus, sim, mouse = x2h
    s = mouse.set_active_step(4)
    assert s.active_step == 4 and s.dpi == 3200 and sim.active == 4
    assert [(c, r, p, pl[0]) for c, r, p, pl in bus.writes] == [(0x05, 0x01, 1, 4)]


def test_set_active_step_skips_the_write_when_already_there(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_active_step(2).active_step == 2 and bus.writes == []


def test_set_active_step_repairs_an_out_of_range_step(x2h):
    bus, sim, mouse = x2h
    sim.active = 9  # left by an interrupted table write
    assert mouse.read_settings().active_out_of_range
    s = mouse.set_active_step(4)
    assert s.active_step == 4 and not s.active_out_of_range


def test_set_active_step_out_of_range(x2h):
    bus, sim, mouse = x2h
    with pytest.raises(InvalidValue):
        mouse.set_active_step(5)
    with pytest.raises(InvalidValue):
        mouse.set_active_step(True)
    assert bus.writes == []


def test_set_active_step_of_another_profile(x2h):
    bus, sim, mouse = x2h
    mouse.set_active_step(1, profile=3)
    assert sim.profiles[3].active == 1 and sim.profiles[1].active == 2


def test_set_active_profile(x2h):
    bus, sim, mouse = x2h
    sim.profiles[2].steps = [(1000, 1000), (2000, 2000)]
    s = mouse.set_active_profile(2)
    assert (s.active_profile, s.profile, s.steps) == (2, 2, (1000, 2000))
    assert bus.dongle.writes_to(0x02, 0x06) == [[0] * 13]
    assert [w[2] for w in bus.writes] == [2]  # the profile goes in the profile byte


def test_set_active_profile_out_of_range():
    bus = SimulatedBus.single(profile_count=4)
    with pytest.raises(InvalidValue):
        open_device("", bus).set_active_profile(5)
    assert bus.writes == []


def test_set_dpi_of_the_active_step(x2h):
    bus, sim, mouse = x2h
    s = mouse.set_dpi(1230)
    assert s.steps == (400, 1230, 1600, 3200) and s.steps_y == (400, 1230, 1600, 3200) and s.active_step == 2
    [table] = bus.dongle.writes_to(0x05, 0x04)
    assert table[:2] == [2, 4]


def test_set_dpi_of_another_step(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_dpi(6400, step=4).steps == (400, 800, 1600, 6400)


@pytest.mark.parametrize("value", [40, 32010, 1234, "800"])
def test_set_dpi_refuses_values_off_the_model_range(x2h, value):
    bus, sim, mouse = x2h
    with pytest.raises(InvalidValue):
        mouse.set_dpi(value)
    assert bus.writes == []


def test_wired_models_take_their_own_dpi_range():
    bus = SimulatedBus(SimulatedCable(SimulatedMouse(0x1401)))
    mouse = open_device("", bus)
    assert mouse.set_dpi(26000).dpi == 26000
    for bad in (26050, 1230):
        with pytest.raises(InvalidValue):
            mouse.set_dpi(bad)


def test_set_dpi_steps_keeps_the_y_of_unchanged_steps(x2h):
    bus, sim, mouse = x2h
    sim.current.steps = [(400, 300), (800, 800), (1600, 1600), (3200, 3200)]
    s = mouse.set_dpi_steps([400, 900, 1600], active=3)
    assert s.steps == (400, 900, 1600) and s.steps_y == (300, 900, 1600) and s.active_step == 3
    assert bus.dongle.writes_to(0x05, 0x01)[-1][0] == 3  # the active step is set on its own too


def test_set_dpi_steps_keeps_values_off_the_grid_that_are_already_there(x2h):
    bus, sim, mouse = x2h
    sim.steps = [55, 800]
    assert mouse.set_dpi_steps([55, 800, 1600]).steps == (55, 800, 1600)
    with pytest.raises(InvalidValue):
        mouse.set_dpi_steps([56, 800])


def test_set_dpi_steps_clamps_the_kept_step(x2h):
    bus, sim, mouse = x2h
    sim.active = 4
    assert mouse.set_dpi_steps([400, 800]).active_step == 2


@pytest.mark.parametrize("values", [[], [400] * 7])
def test_set_dpi_steps_count(x2h, values):
    bus, sim, mouse = x2h
    with pytest.raises(InvalidValue):
        mouse.set_dpi_steps(values)


def test_set_dpi_steps_unchanged_writes_nothing(x2h):
    bus, sim, mouse = x2h
    mouse.set_dpi_steps([400, 800, 1600, 3200])
    assert bus.writes == []


def test_set_polling_rate_per_connection(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_polling_rate(500).polling_hz == 500 and sim.polling == 0x04
    with pytest.raises(InvalidValue, match="1K dongle"):
        mouse.set_polling_rate(8000)
    with pytest.raises(InvalidValue):
        mouse.set_polling_rate(333)
    assert bus.dongle.writes_to(0x01, 0x09) == [[0x04] + [0] * 12]
    k8 = SimulatedBus(SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5404))
    assert open_device("", k8).set_polling_rate(8000).polling_hz == 8000


@pytest.mark.parametrize("mm, raw", [(0.7, (2, 7)), (1, (2, 10)), (2.0, (2, 20))])
def test_set_lift_off_tenths(mm, raw):
    bus = SimulatedBus.single(lift_off=20 if mm != 2.0 else 7)
    s = open_device("", bus).set_lift_off(mm)
    assert s.lift_off_raw == raw and s.lift_off_mm == mm


def test_set_lift_off_whole_millimetres():
    bus = SimulatedBus(SimulatedCable(SimulatedMouse(0x1402, lift_off=10)))
    mouse = open_device("", bus)
    s = mouse.set_lift_off(2)
    assert s.lift_off_mm == 2.0 and s.lift_off_raw == (1, 0)
    assert bus.devices[0].writes_to(0x07, 0x02) == [[0x01, 0x01] + [0] * 11]
    with pytest.raises(InvalidValue):
        mouse.set_lift_off(0.7)


@pytest.mark.parametrize("mm", [1.5, 0.75, 3, 0])
def test_set_lift_off_refuses_other_distances(x2h, mm):
    bus, sim, mouse = x2h
    with pytest.raises(InvalidValue):
        mouse.set_lift_off(mm)
    assert bus.writes == []


def test_set_lift_off_skips_the_write_when_already_there(x2h):
    bus, sim, mouse = x2h
    mouse.set_lift_off(1.0)
    assert bus.writes == []


@pytest.mark.parametrize(
    "setter, field, register",
    [("set_angle_snap", "angle_snap", 0x04), ("set_ripple", "ripple", 0x03), ("set_motion_sync", "motion_sync", 0x05)],
)
def test_switches(x2h, setter, field, register):
    bus, sim, mouse = x2h
    assert getattr(getattr(mouse, setter)(True), field) is True and getattr(sim, field) is True
    assert getattr(getattr(mouse, setter)(False), field) is False
    assert [p[0] for p in bus.dongle.writes_to(0x07, register)] == [1, 0]
    with pytest.raises(InvalidValue):
        getattr(mouse, setter)(1)


def test_set_debounce(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_debounce(8).debounce_ms == 8
    for bad in (16, 20, -1):
        with pytest.raises(InvalidValue):
            mouse.set_debounce(bad)
    xlite = open_device("", SimulatedBus.single(pid=0x3401))
    assert xlite.set_debounce(20).debounce_ms == 20


def test_set_sleep_timer(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_sleep_timer(300).sleep_seconds == 300 and sim.sleep_seconds == 300
    assert bus.dongle.writes_to(0x08, 0x05) == [[0x2C, 0x01] + [0] * 11]
    for bad in (29, 901):
        with pytest.raises(InvalidValue):
            mouse.set_sleep_timer(bad)


def test_set_low_power(x2h):
    bus, sim, mouse = x2h
    assert mouse.set_low_power(25).low_power == 25
    with pytest.raises(InvalidValue):
        mouse.set_low_power(101)


def test_no_power_settings_on_a_wired_only_mouse():
    bus = SimulatedBus(SimulatedCable(SimulatedMouse(0x1403)))
    mouse = open_device("", bus)
    with pytest.raises(NotSupported):
        mouse.set_sleep_timer(60)
    with pytest.raises(NotSupported):
        mouse.set_low_power(10)
    assert bus.writes == []


def test_set_led_effect_and_brightness(x2h):
    bus, sim, mouse = x2h
    s = mouse.set_led_effect(2)
    assert (s.led_effect, s.led_speed) == (2, 50)  # breathing needs a speed
    assert mouse.set_led_effect(2, speed=80).led_speed == 80
    assert mouse.set_led_brightness(40).led_brightness == 40
    with pytest.raises(InvalidValue):
        mouse.set_led_effect(3)
    with pytest.raises(InvalidValue):
        mouse.set_led_effect(1, speed=101)
    with pytest.raises(InvalidValue):
        mouse.set_led_brightness(256)


def test_an_led_effect_on_a_dark_led_turns_the_brightness_up(x2h):
    bus, sim, mouse = x2h
    sim.current.led_effect, sim.current.led_brightness = 0, 0
    s = mouse.set_led_effect(1)
    assert s.led_effect == 1 and s.led_brightness == 128


def test_set_led_color_paints_every_step(x2h):
    bus, sim, mouse = x2h
    s = mouse.set_led_color((10, 200, 10))
    assert s.led_color == (10, 200, 10)
    assert all(sim.current.colors[n] == (10, 200, 10) for n in range(1, 5))
    assert len(bus.dongle.writes_to(0x05, 0x05)) == 4
    with pytest.raises(InvalidValue):
        mouse.set_led_color((0, 0, 256))
    with pytest.raises(InvalidValue):
        mouse.set_led_color((0, 0))


def test_set_led_color_gives_up_when_the_mouse_does_not_take_it(x2h):
    bus, sim, mouse = x2h
    sim.ignore.add((0x05, 0x05))
    with pytest.raises(VerifyFailed):
        mouse.set_led_color((1, 2, 3))
    assert len(bus.dongle.writes_to(0x05, 0x05)) == 8  # every step, then every step once more


def test_status_led_only_behind_the_5403():
    led = SimulatedBus(SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403))
    assert open_device("", led).set_dongle_led(2).dongle_led == 2
    k1 = SimulatedBus.single()
    with pytest.raises(NotSupported):
        open_device("", k1).set_dongle_led(2)
    with pytest.raises(InvalidValue):
        open_device("", led).set_dongle_led(0)
    assert k1.writes == []


def test_apply_by_name(x2h):
    bus, sim, mouse = x2h
    assert mouse.apply("polling", 250).polling_hz == 250
    assert mouse.apply("lod", 0.7).lift_off_mm == 0.7
    assert mouse.apply("step", 1).active_step == 1
    with pytest.raises(InvalidValue):
        mouse.apply("factory_reset", 1)


def test_a_write_the_mouse_does_not_take_fails_verification(x2h):
    bus, sim, mouse = x2h
    sim.ignore.add((0x01, 0x09))
    with pytest.raises(VerifyFailed):
        mouse.set_polling_rate(500)


def test_a_busy_mouse_is_read_back_again(x2h):
    bus, sim, mouse = x2h
    sim.busy_after_write = 3
    assert mouse.set_polling_rate(250).polling_hz == 250


def test_an_asleep_mouse_is_not_written():
    bus = SimulatedBus.single(asleep=True)
    with pytest.raises(MouseAsleep):
        open_device("", bus).set_active_step(1)
    assert bus.writes == []


def test_unknown_mouse_is_never_written():
    bus = SimulatedBus.single(pid=0x3414)  # X2 CrazyLight speaks another protocol
    mouse = open_device("", bus)
    assert mouse.read_settings().dpi == 800  # still read
    for call in (lambda: mouse.set_active_step(1), lambda: mouse.set_polling_rate(500), lambda: mouse.set_lift_off(1)):
        with pytest.raises(NotSupported):
            call()
    assert bus.writes == []


def test_another_mouse_paired_since_discovery_is_not_written(x2h):
    bus, sim, mouse = x2h
    bus.dongle.mouse = SimulatedMouse(0x3401)
    with pytest.raises(MouseChanged):
        mouse.set_polling_rate(500)
    assert bus.writes == []


def test_every_write_is_an_allowed_register():
    bus = multi_bus()
    for info in discover(bus):
        m = open_device(info.id, bus)
        s = m.read_settings()
        m.set_active_step(1)
        m.set_polling_rate(125)
        m.set_lift_off(2)
        m.set_debounce(4)
        m.set_angle_snap(not s.angle_snap)
        m.set_led_brightness(10)
        if s.link.has_battery:
            m.set_sleep_timer(900)
            m.set_low_power(30)
        if s.link.has_status_led:
            m.set_dongle_led(2)
    assert bus.writes and only_allowed_writes(bus)
    assert not any((c, r) in ((0x01, 0x0C), (0x02, 0x05), (0x04, 0x01)) or c == 0x06 for c, r, _, _ in bus.writes)


def test_the_real_backend_without_a_simulator(monkeypatch):
    monkeypatch.delenv(library.SIMULATOR_ENV, raising=False)
    assert isinstance(library.default_backend(), HidapiBackend)
    assert isinstance(library.default_backend({library.SIMULATOR_ENV: "1"}), SimulatedBus)
    assert isinstance(library.gateway(SimulatedBus()), HidGateway)


def test_hidapi_backend_with_a_fake_hid_module(monkeypatch):
    import sys
    import types

    opened = []

    class Device:
        def open_path(self, path):
            opened.append(path)

    fake = types.SimpleNamespace(enumerate=lambda vid, pid: [{"vid": vid, "pid": pid}], device=Device)
    monkeypatch.setitem(sys.modules, "hid", fake)
    assert HidapiBackend().enumerate() == [{"vid": 0x3710, "pid": 0}]
    assert isinstance(HidapiBackend().open(b"p"), Device) and opened == [b"p"]


def test_listing_failures_become_no_dongle():
    class Broken(SimulatedBus):
        def enumerate(self):
            raise OSError("usb stack gone")

    with pytest.raises(NoDongle, match="cannot list USB devices"):
        discover(Broken())


def test_the_same_path_listed_twice_is_one_device():
    bus = SimulatedBus.single()
    entries = bus.enumerate()

    class Twice(SimulatedBus):
        def enumerate(self):
            return entries + entries

    assert len(discover(Twice(*bus.devices))) == 1


def test_a_dongle_that_does_not_answer_is_listed_without_a_mouse():
    bus = SimulatedBus.single()
    bus.dongle.drop = 99
    bus.timing = {**SimulatedBus.timing, "timeout": 0.02}
    [d] = discover(bus)
    assert d.link.mouse_pid == 0


def test_a_transfer_error_in_discovery_skips_that_dongle():
    working = SimulatedDongle(SimulatedMouse(0x3401))
    broken = SimulatedDongle(SimulatedMouse())

    def gone(data):
        raise OSError("device removed")

    broken.send_feature_report = gone
    assert [d.link.mouse_pid for d in discover(SimulatedBus(broken, working))] == [0x3401]


def test_session_errors_inside_the_block_become_no_dongle():
    bus = SimulatedBus.single()
    g = HidGateway(bus)
    [d] = g.discover()
    with pytest.raises(NoDongle, match="transfer failed"):
        with g.session(d) as s:
            assert s.link.mouse_pid == 0x3403
            raise OSError("pulled out")
    assert bus.dongle.opened == bus.dongle.closed


def test_session_wait_busy_uses_the_backend_timing():
    bus = SimulatedBus.single()
    g = HidGateway(bus)
    with g.session(g.discover()[0]) as s:
        s.wait_busy()  # 0 s on the simulator
        assert s.transport.busy_retry_delay == 0


def test_only_a_discovered_interface_is_opened():
    """DeviceInfo is public: a device built by hand must not make the gateway open any HID path."""
    from pulsar_mouse.domain.devices import DeviceInfo
    from pulsar_mouse.domain.link import Link

    bus = SimulatedBus.single()
    gateway = HidGateway(bus)
    dongle = bus.dongle
    forged = [
        DeviceInfo("a", dongle.paths[0], Link(0x5402, 0x3403)),  # interface 0 of a dongle
        DeviceInfo("b", dongle.path, Link(0x5404, 0x3403)),  # a known path with another PID
    ]
    for info in forged:
        with pytest.raises(NotSupported, match="not a device interface discovery found"):
            with gateway.session(info):
                pass  # pragma: no cover - never reached
    with pytest.raises(NoDongle, match="no longer connected"):  # a path that is not there at all
        with gateway.session(DeviceInfo("c", b"elsewhere", Link(0x5402, 0x3403))):
            pass  # pragma: no cover - never reached
    # discovery ran again and asked the dongle who is paired (01/84, on interface 3); nothing else was sent or opened
    assert 0 not in dongle.opened_interfaces and all((f[1], f[2]) == (0x01, 0x84) for f in bus.sent)


def test_a_device_found_by_another_gateway_is_checked_again():
    bus = SimulatedBus.single()
    [info] = HidGateway(bus).discover()
    with HidGateway(bus).session(info) as session:
        assert session.read_battery().percent == 64


def test_a_held_mouse_whose_dongle_was_unplugged_is_no_longer_connected():
    """Each call fails with NoDongle after a listing only: the other dongles are not asked again (01/84)."""
    stays, goes = SimulatedDongle(SimulatedMouse()), SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    bus = SimulatedBus(stays, goes)
    infos = discover(bus)
    mouse = open_device(next(i for i in infos if i.link.link_pid == 0x5403).id, bus)
    mouse.read_battery()
    bus.unplug(goes)
    with pytest.raises(NoDongle):  # the open fails at once
        mouse.read_battery()
    mouse.gateway.discover()  # another user of the gateway (the property inspector's device list) noticed meanwhile
    asked = len(stays.sent)
    for _ in range(2):
        with pytest.raises(NoDongle, match="no longer connected"):
            mouse.read_battery()
    assert len(stays.sent) == asked


def test_a_listed_dongle_that_cannot_be_opened_does_not_rediscover():
    """Plugged in but held by another program: "cannot open", without asking the other dongles again (01/84)."""
    stays, held = SimulatedDongle(SimulatedMouse()), SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    bus = SimulatedBus(stays, held)
    mouse = open_device(next(i for i in discover(bus) if i.link.link_pid == 0x5403).id, bus)
    mouse.read_battery()
    real_open = bus.open

    def refuse(path):
        if path == held.path:
            raise OSError("access denied (held by another program)")
        return real_open(path)

    bus.open = refuse
    mouse.gateway.discover()  # another user of the gateway rediscovers meanwhile: the held dongle is not identified
    asked = len(stays.sent)
    for _ in range(2):
        with pytest.raises(NoDongle, match="cannot open"):
            mouse.read_battery()
    assert len(stays.sent) == asked

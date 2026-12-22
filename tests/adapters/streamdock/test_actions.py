"""The knob and key controllers (adapters/streamdock/actions), dispatched through the plugin runtime, on the
whole stack: monitor registry -> HID gateway -> simulated devices."""

import json

import pytest

from pulsar_mouse import discover
from pulsar_mouse.adapters import render
from pulsar_mouse.adapters.hid.gateway import HidGateway
from pulsar_mouse.adapters.render import Picture
from pulsar_mouse.adapters.simulator import SimulatedBus, SimulatedCable, SimulatedDongle, SimulatedMouse, multi_bus
from pulsar_mouse.adapters.streamdock.actions import action_factory
from pulsar_mouse.adapters.streamdock.runtime.plugin import Plugin
from pulsar_mouse.application.monitor import MonitorRegistry

KNOB = "com.unotakashi.pulsarmouse.knob"
KEY = "com.unotakashi.pulsarmouse.key"


class FakeWS:
    def __init__(self):
        self.sent = []

    def send(self, message):
        self.sent.append(json.loads(message))

    def of(self, context, event):
        return [m for m in self.sent if m.get("context") == context and m["event"] == event]

    def images(self, context):
        return [m["payload"]["image"] for m in self.of(context, "setImage")]


class FakeTimer:
    def __init__(self):
        self.intervals = {}

    def set_interval(self, key, delay, callback):
        self.intervals[key] = (delay, callback)

    def clear_interval(self, key):
        self.intervals.pop(key, None)


class Rig:
    def __init__(self, monkeypatch, bus):
        self.bus = bus
        self.jobs = []
        registry = MonitorRegistry(HidGateway(bus), run_in_background=self.jobs.append)
        self.plugin = Plugin(0, "plugin-uuid", "registerPlugin", action_factory(registry), connect=False)
        self.ws = FakeWS()
        self.plugin.ws = self.ws
        self.plugin.timer = FakeTimer()

    @property
    def dongle(self):
        return self.bus.dongle

    @property
    def mouse(self):
        return self.bus.mouse

    def run(self):
        while self.jobs:
            self.jobs.pop(0)()

    def send(self, event, action, context, **payload):
        self.plugin.handle({"event": event, "action": action, "context": context, "payload": payload})
        self.run()

    def step_writes(self):
        return [p[0] for p in self.dongle.writes_to(0x05, 0x01)]


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch, SimulatedBus.single())


def url(draw, *args):
    return render.data_url(draw(Picture(*args)))


def dpi_url(draw, mouse, label="X2H V3", active=None):
    a = active or mouse.active
    return url(draw, label, str(mouse.steps[a - 1]), "DPI", a, len(mouse.steps), mouse.battery, mouse.charging)


def knob_url(mouse, label="X2H V3", active=None):
    return dpi_url(render.draw_knob, mouse, label, active)


def key_url(mouse, label="X2H V3"):
    return dpi_url(render.draw_key, mouse, label)


def test_knob_shows_model_dpi_and_battery_with_no_title(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    assert rig.ws.images("k")[-1] == knob_url(rig.mouse)
    assert [m["payload"]["title"] for m in rig.ws.of("k", "setTitle")] == [""]


def test_label_can_be_the_word_mouse(rig):
    rig.send("willAppear", KNOB, "k", settings={"label": "mouse"}, controller="Knob")
    assert rig.ws.images("k")[-1] == knob_url(rig.mouse, label="Mouse")
    rig.send("didReceiveSettings", KNOB, "k", settings={"label": "model"})
    assert rig.ws.images("k")[-1] == knob_url(rig.mouse)


def test_unknown_model_falls_back_to_mouse(monkeypatch):
    rig = Rig(monkeypatch, SimulatedBus.single(pid=0x3414))
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    assert rig.ws.images("k")[-1] == knob_url(rig.mouse, label="Mouse")


def test_knob_turn_changes_the_step_and_stops_at_the_ends(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.step_writes() == [3] and rig.ws.images("k")[-1] == knob_url(rig.mouse)
    rig.send("dialRotate", KNOB, "k", ticks=5)
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.step_writes() == [3, 4]
    assert not rig.ws.of("k", "showAlert")


def test_knob_press_reads_again(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.mouse.battery = 63
    rig.send("dialUp", KNOB, "k")
    assert rig.ws.images("k")[-1] == knob_url(rig.mouse)


@pytest.mark.parametrize(
    "control, ticks, check",
    [
        ("polling", -1, lambda m: m.polling == 0x04),
        ("lod", -1, lambda m: m.lift_off == 7),
        ("lod", 1, lambda m: m.lift_off == 20),
        ("profile", 2, lambda m: m.profile == 3),
        ("debounce", 1, lambda m: m.debounce == 4),
        ("sleep", 1, lambda m: m.sleep_seconds == 120),
        ("low_power", -1, lambda m: m.low_power == 5),
    ],
)
def test_knob_controls(rig, control, ticks, check):
    rig.send("willAppear", KNOB, "k", settings={"control": control}, controller="Knob")
    rig.send("dialRotate", KNOB, "k", ticks=ticks)
    assert check(rig.mouse)
    assert rig.step_writes() == [] and not rig.ws.of("k", "showAlert")


def test_knob_polling_stops_at_the_connection_limit(rig):
    rig.send("willAppear", KNOB, "k", settings={"control": "polling"}, controller="Knob")
    rig.send("dialRotate", KNOB, "k", ticks=3)  # already at 1000 Hz, the most a 1K dongle takes
    assert rig.dongle.writes_to(0x01, 0x09) == [] and not rig.ws.of("k", "showAlert")
    rig.send("dialRotate", KNOB, "k", ticks=-9)
    assert rig.mouse.polling == 0x01


def test_knob_picture_shows_the_controlled_value(rig):
    rig.send("willAppear", KNOB, "k", settings={"control": "polling"}, controller="Knob")
    want = url(render.draw_knob, "X2H V3", "1000", "Hz", 4, 4, 64, False, "POLLING")
    assert rig.ws.images("k")[-1] == want
    rig.send("didReceiveSettings", KNOB, "k", settings={"control": "lod"})
    want = url(render.draw_knob, "X2H V3", "1.0", "mm", 2, 3, 64, False, "LIFT-OFF")
    assert rig.ws.images("k")[-1] == want


def test_an_unknown_control_is_the_dpi(rig):
    rig.send("willAppear", KNOB, "k", settings={"control": "nope"}, controller="Knob")
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.step_writes() == [3]


def test_knob_sleep_on_a_wired_mouse_alerts(monkeypatch):
    rig = Rig(monkeypatch, SimulatedBus(SimulatedCable(SimulatedMouse(0x1401))))
    rig.send("willAppear", KNOB, "k", settings={"control": "sleep"}, controller="Knob")
    want = url(render.draw_knob, "Xlite V3 Wired", "N/A", "", None, 0, None, False, "SLEEP")
    assert rig.ws.images("k")[-1] == want
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.ws.of("k", "showAlert") and rig.bus.writes == []


def test_key_next_wraps_around(rig):
    rig.send("willAppear", KEY, "y", settings={"press": "next"}, controller="Keypad")
    for _ in range(3):
        rig.send("keyUp", KEY, "y", settings={"press": "next"})
    assert rig.step_writes() == [3, 4, 1]
    assert rig.ws.images("y")[-1] == key_url(rig.mouse)


def test_key_previous(rig):
    rig.send("willAppear", KEY, "y", settings={"press": "previous"}, controller="Keypad")
    rig.send("keyUp", KEY, "y", settings={"press": "previous"})
    rig.send("keyUp", KEY, "y", settings={"press": "previous"})
    assert rig.step_writes() == [1, 4]


def test_key_default_is_next(rig):
    rig.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    rig.send("keyUp", KEY, "y", settings={})
    assert rig.step_writes() == [3]


def test_key_refresh_only_reads(rig):
    rig.send("willAppear", KEY, "y", settings={"press": "refresh"}, controller="Keypad")
    rig.mouse.active = 4  # changed with the mouse's own button
    rig.send("keyUp", KEY, "y", settings={"press": "refresh"})
    assert rig.bus.writes == [] and rig.ws.images("y")[-1] == key_url(rig.mouse)


@pytest.mark.parametrize(
    "press, presses, check",
    [
        ("polling", 1, lambda m: m.polling == 0x01),  # 1000 Hz wraps around to 125 Hz
        ("polling", 2, lambda m: m.polling == 0x02),
        ("lod", 1, lambda m: m.lift_off == 20),
        ("lod", 2, lambda m: m.lift_off == 7),
        ("profile", 1, lambda m: m.profile == 2),
        ("motion_sync", 1, lambda m: m.motion_sync),
        ("motion_sync", 2, lambda m: not m.motion_sync),
        ("angle_snap", 1, lambda m: m.angle_snap),
        ("ripple", 1, lambda m: m.ripple),
    ],
)
def test_key_presses(rig, press, presses, check):
    rig.send("willAppear", KEY, "y", settings={"press": press}, controller="Keypad")
    for _ in range(presses):
        rig.send("keyUp", KEY, "y", settings={"press": press})
    assert check(rig.mouse) and rig.step_writes() == []


def test_key_toggle_picture(rig):
    rig.send("willAppear", KEY, "y", settings={"press": "motion_sync"}, controller="Keypad")
    off = url(render.draw_key, "X2H V3", "OFF", "", None, 0, 64, False, "MOTION SYNC")
    on = url(render.draw_key, "X2H V3", "ON", "", None, 0, 64, False, "MOTION SYNC")
    assert rig.ws.images("y")[-1] == off
    rig.send("keyUp", KEY, "y", settings={"press": "motion_sync"})
    assert rig.ws.images("y")[-1] == on


def test_key_profile_picture(rig):
    rig.send("willAppear", KEY, "y", settings={"press": "profile"}, controller="Keypad")
    want = url(render.draw_key, "X2H V3", "1", "of 6", 1, 6, 64, False, "PROFILE")
    assert rig.ws.images("y")[-1] == want


def test_knob_and_key_follow_each_other(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.ws.images("y")[-1] == key_url(rig.mouse)


def test_alert_when_the_mouse_refuses(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.mouse.asleep = True
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.ws.of("k", "showAlert")


def test_alert_when_nothing_can_change(monkeypatch):
    rig = Rig(monkeypatch, SimulatedBus.single(pid=0x3414))
    rig.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    rig.send("keyUp", KEY, "y", settings={})
    rig.send("keyUp", KEY, "y", settings={"press": "ripple"})
    assert rig.bus.writes == [] and len(rig.ws.of("y", "showAlert")) == 2


def test_only_changed_pictures_are_sent(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    count = len(rig.ws.images("k"))
    rig.send("dialUp", KNOB, "k")  # same reading again
    assert len(rig.ws.images("k")) == count


def test_leaving_stops_polling(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    rig.send("willDisappear", KNOB, "k")
    assert rig.plugin.timer.intervals
    rig.send("deleteAction", KEY, "y")
    assert rig.plugin.timer.intervals == {} and rig.plugin.actions == {}


def test_unknown_action_is_ignored(rig):
    rig.send("willAppear", "com.unotakashi.pulsarmouse.nope", "x", settings={})
    assert rig.plugin.actions == {}


def test_a_failing_handler_does_not_break_dispatch(rig, monkeypatch):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    monkeypatch.setattr(rig.plugin.actions["k"], "on_dial_up", lambda payload: 1 / 0)
    rig.send("dialUp", KNOB, "k")  # logged, not raised
    rig.send("dialRotate", KNOB, "k", ticks=1)
    assert rig.step_writes() == [3]


# --- several devices ----------------------------------------------------------------------------------------


@pytest.fixture
def desk(monkeypatch):
    return Rig(monkeypatch, multi_bus())


def test_each_action_shows_its_own_device(desk):
    ids = {d.name: d.id for d in discover(desk.bus)}
    xlite = ids["Xlite v4 (8K dongle)"]
    desk.send("willAppear", KNOB, "a", settings={}, controller="Knob")
    desk.send("willAppear", KNOB, "b", settings={"device": xlite, "control": "polling"}, controller="Knob")
    first = url(render.draw_knob, "X2H V3", "800", "DPI", 2, 4, 64, False)
    assert desk.ws.images("a")[-1] == first
    xlite_pic = url(render.draw_knob, "Xlite v4", "8000", "Hz", 7, 7, 90, False, "POLLING")
    assert desk.ws.images("b")[-1] == xlite_pic
    desk.send("dialRotate", KNOB, "b", ticks=-1)
    assert desk.bus.devices[1].mouse.polling == 0x20 and desk.bus.devices[0].mouse.polling == 0x08


def test_changing_the_device_setting_follows_the_new_device(desk):
    ids = {d.name: d.id for d in discover(desk.bus)}
    desk.send("willAppear", KEY, "y", settings={"press": "next"}, controller="Keypad")
    desk.send("didReceiveSettings", KEY, "y", settings={"press": "next", "device": ids["X2 V3 (cable)"]})
    want = url(render.draw_key, "X2 V3", "800", "DPI", 1, 2, 35, True)
    assert desk.ws.images("y")[-1] == want
    desk.send("keyUp", KEY, "y", settings={"press": "next", "device": ids["X2 V3 (cable)"]})
    assert desk.bus.devices[3].writes_to(0x05, 0x01) == [[2] + [0] * 12]  # over the cable
    assert desk.bus.devices[0].writes == []
    old_monitor = desk.plugin.actions["y"].registry.monitor("")
    assert "y" not in old_monitor._subscribers


def test_a_device_that_is_not_connected_shows_no_reading(desk):
    desk.send("willAppear", KNOB, "k", settings={"device": "5402-3409-pdeadbeef00"}, controller="Knob")  # an X3
    want = url(render.draw_knob, "Mouse", None, "DPI", None, 0, None, False)
    assert desk.ws.images("k")[-1] == want


def test_list_devices_for_the_property_inspector(desk):
    desk.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    desk.send("sendToPlugin", KNOB, "k", request="listDevices")
    [message] = desk.ws.of("k", "sendToPropertyInspector")
    assert message["action"] == KNOB
    names = [d["name"] for d in message["payload"]["devices"]]
    assert names == ["X2H V3 (1K dongle)", "Xlite v4 (8K dongle)", "X2 V3 (cable)", "Xlite V3 Wired (cable)"]
    assert all({"id", "name", "aliases"} <= set(d) for d in message["payload"]["devices"])


def test_other_property_inspector_messages_are_ignored(desk):
    desk.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    desk.send("sendToPlugin", KEY, "y", request="something else")
    assert desk.ws.of("y", "sendToPropertyInspector") == []


def test_two_identical_mice_on_two_dongles(monkeypatch):
    rig = Rig(monkeypatch, SimulatedBus(SimulatedDongle(SimulatedMouse()), SimulatedDongle(SimulatedMouse())))
    infos = discover(rig.bus)
    a, b = (d.id for d in infos)
    dongle_a, dongle_b = ([dev for dev in rig.bus.devices if dev.path == d.address][0] for d in infos)
    rig.send("willAppear", KEY, "a", settings={"device": a}, controller="Keypad")
    rig.send("willAppear", KEY, "b", settings={"device": b}, controller="Keypad")
    rig.send("keyUp", KEY, "b", settings={"device": b})
    assert dongle_a.writes == [] and dongle_b.writes_to(0x05, 0x01) == [[3] + [0] * 12]


def test_a_knob_turn_of_zero_ticks_does_nothing(rig):
    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    rig.send("dialRotate", KNOB, "k", ticks=0)
    rig.send("dialRotate", KNOB, "k")
    assert rig.bus.writes == []


def test_a_late_view_from_the_old_device_is_dropped(desk):
    desk.send("willAppear", KEY, "y", settings={}, controller="Keypad")
    action = desk.plugin.actions["y"]
    old = action.monitor
    ids = [d.id for d in discover(desk.bus)]
    desk.send("didReceiveSettings", KEY, "y", settings={"device": ids[1]})
    count = len(desk.ws.images("y"))
    action._from(old, old.view())  # a view the old monitor had already sent off
    assert len(desk.ws.images("y")) == count


def test_the_base_action_shows_the_dpi():
    from pulsar_mouse.adapters.streamdock.actions.base import MouseAction

    assert MouseAction.shown(object()) == "dpi"


def test_an_older_view_delivered_late_does_not_replace_the_picture(rig):
    """Views arrive on several threads; the picture is always drawn from the latest one."""
    from pulsar_mouse.application.monitor import View

    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    knob = rig.plugin.actions["k"]
    latest = rig.ws.images("k")[-1]
    knob.show(View())  # an old view ("nothing read yet") that a slow thread delivers last
    assert rig.ws.images("k")[-1] == latest


def test_pictures_are_drawn_one_at_a_time(rig):
    import threading

    from pulsar_mouse.application.monitor import View

    rig.send("willAppear", KNOB, "k", settings={}, controller="Knob")
    knob = rig.plugin.actions["k"]
    inside, overlaps = [], []
    original = knob.set_image

    def set_image(url):
        if inside:
            overlaps.append(url)
        inside.append(url)
        threading.Event().wait(0.01)
        inside.pop()
        original(url)

    knob.set_image = set_image
    knob._image = None
    threads = [threading.Thread(target=knob.show, args=(View(),)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert overlaps == []

"""The shared monitors (application/monitor.py): polling, sharing, the registry, serialised changes. Fake ports."""

import threading

import pytest

from pulsar_mouse.application.monitor import POLL_KEY, MonitorRegistry, View, start_thread
from pulsar_mouse.application.use_cases import Reading
from pulsar_mouse.domain.errors import NoDongle
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.writes import Write
from tests.application.fakes import FakeDevice, FakeGateway, FakeScheduler, RecordingLog
from tests.factories import make_device, make_settings


class Rig:
    def __init__(self, *devices):
        self.devices = list(devices) or [FakeDevice()]
        self.gateway = FakeGateway(*self.devices)
        self.jobs = []
        self.log = RecordingLog()
        self.registry = MonitorRegistry(self.gateway, run_in_background=self.jobs.append, log=self.log)
        self.scheduler = FakeScheduler()

    @property
    def device(self):
        return self.devices[0]

    def run(self):
        while self.jobs:
            self.jobs.pop(0)()

    def watch(self, device_id="", key="a"):
        views = []
        m = self.registry.monitor(device_id)
        m.subscribe(key, views.append, self.scheduler)
        self.run()
        return m, views

    def writes(self, category, register):
        return [w.payload[0] for w in self.gateway.writes if (w.category, w.register) == (category, register)]


@pytest.fixture
def rig():
    return Rig()


def test_first_subscriber_starts_polling_and_reads(rig):
    views = []
    rig.registry.monitor("").subscribe("a", views.append, rig.scheduler)
    assert views[0].settings is None  # told at once, before the first reading
    rig.run()
    assert views[-1].dpi == 800 and views[-1].percent == 64 and views[-1].device.name == "X2H V3 (1K dongle)"
    assert POLL_KEY in rig.scheduler.intervals and rig.scheduler.intervals[POLL_KEY][0] == 30_000


def test_subscribers_share_one_poll(rig):
    m, a = rig.watch()
    sessions = rig.device.sessions
    b = []
    m.subscribe("b", b.append, rig.scheduler)
    rig.run()
    assert rig.device.sessions == sessions  # the second subscriber got the shared view, no extra read
    assert b[-1].dpi == 800 and m.subscribers == ("a", "b")
    rig.scheduler.intervals[POLL_KEY][1]()
    rig.run()
    assert a[-1] == b[-1]


def test_a_subscriber_before_any_reading_triggers_a_read(rig):
    rig.device.asleep = True
    m, _ = rig.watch(key="a")
    rig.device.asleep = False
    b = []
    m.subscribe("b", b.append, rig.scheduler)
    rig.run()
    assert b[-1].dpi == 800


def test_last_unsubscribe_stops_polling(rig):
    m = rig.registry.monitor("")
    m.subscribe("a", lambda v: None, rig.scheduler)
    m.subscribe("b", lambda v: None, rig.scheduler)
    m.unsubscribe("a")
    assert POLL_KEY in rig.scheduler.intervals
    m.unsubscribe("b")
    assert rig.scheduler.intervals == {}
    m.unsubscribe("b")  # twice is harmless


def test_one_monitor_per_device_setting_with_its_own_timer():
    rig = Rig(FakeDevice(make_device(address=b"a")), FakeDevice(make_device(Link(0x5403, 0x3401), address=b"b")))
    ids = [d.info.id for d in rig.devices]
    a, va = rig.watch(ids[0], "a")
    b, vb = rig.watch(ids[1], "b")
    assert rig.registry.monitor(ids[0]) is a and a is not b
    assert va[-1].device.id == ids[0] and vb[-1].device.id == ids[1]
    assert set(rig.scheduler.intervals) == {f"{POLL_KEY}:{ids[0]}", f"{POLL_KEY}:{ids[1]}"}


def test_the_first_device_and_its_id_stay_in_step(rig):
    first, vf = rig.watch("", "first")
    by_id, vi = rig.watch(vf[-1].device.id, "by-id")
    assert by_id.move("step", +1)
    rig.run()
    assert vi[-1].dpi == 1600 and vf[-1].dpi == 1600  # the other monitor got the read-back, no poll needed


def test_a_shared_reading_skips_monitors_that_are_writing_or_unwatched(rig):
    first, vf = rig.watch("", "first")
    other = rig.registry.monitor(rig.device.info.id)
    other.accept(_reading(rig))  # nobody watches it: ignored
    assert other.view().settings is None
    by_id, vi = rig.watch(rig.device.info.id, "by-id")
    first.move("step", +1)  # first is now writing
    first_write = rig.jobs.pop(0)
    by_id.move("polling", -1)
    rig.run()
    assert vf[-1].is_pending("step")  # the reading shared by by_id did not overwrite first's pending step
    first_write()
    assert vf[-1].dpi == 1600


def _reading(rig):
    return Reading(rig.device.info, rig.device.settings)


def test_move_clamps_at_the_ends(rig):
    m, views = rig.watch()
    assert m.move("step", +5)
    rig.run()
    assert rig.writes(0x05, 0x01) == [4]
    assert m.move("step", +1)
    rig.run()
    assert rig.writes(0x05, 0x01) == [4]  # already at the last step: nothing written


def test_move_wraps_around(rig):
    m, views = rig.watch()
    m.move("step", +3, wrap=True)  # 2 -> 5 -> wraps to 1
    rig.run()
    assert rig.writes(0x05, 0x01) == [1]
    m.move("step", -1, wrap=True)
    rig.run()
    assert rig.writes(0x05, 0x01) == [1, 4]


def test_a_burst_is_shown_at_once_and_written_once(rig):
    m, views = rig.watch()
    m.move("step", +1)
    m.move("step", +1)
    assert views[-1].active == 4 and views[-1].is_pending("step")  # shown before the mouse confirms
    rig.run()
    assert rig.writes(0x05, 0x01) == [4]
    assert not views[-1].pending and views[-1].active == 4


def test_bursts_of_different_settings_are_each_written_once(rig):
    m, views = rig.watch()
    m.move("polling", -1)
    m.move("polling", -1)
    m.move("lod", -1)
    assert views[-1].value("polling") == 250 and views[-1].value("lod") == 0.7
    rig.run()
    assert rig.writes(0x01, 0x09) == [0x02] and len(rig.writes(0x07, 0x02)) == 1
    s = views[-1].settings
    assert (s.polling_hz, s.lift_off_mm) == (250, 0.7) and not views[-1].pending


def test_a_new_value_while_writing_is_written_after(rig):
    m, views = rig.watch()
    m.move("polling", -1)  # 500
    job = rig.jobs.pop(0)
    real_write = m._write

    def write_and_turn_again(kind, value):
        result = real_write(kind, value)
        if value == 500:
            m.move("polling", -1)  # 250, asked while 500 is being written
        return result

    m._write = write_and_turn_again
    job()
    assert rig.writes(0x01, 0x09) == [0x04, 0x02]
    assert views[-1].settings.polling_hz == 250 and not views[-1].pending


def test_a_failed_write_with_a_newer_value_waiting_tries_the_newer_one(rig):
    m, views = rig.watch()
    m.move("polling", -1)  # 500
    job = rig.jobs.pop(0)
    calls = []

    def fail_first(kind, value):
        calls.append(value)
        if len(calls) == 1:
            m.move("polling", -1)  # 250 asked meanwhile
            raise NoDongle("gone for a moment")
        return m.__class__._write(m, kind, value)

    m._write = fail_first
    job()
    assert calls == [500, 250] and views[-1].settings.polling_hz == 250


def test_toggle(rig):
    m, views = rig.watch()
    assert m.toggle("motion_sync")
    rig.run()
    assert rig.device.settings.motion_sync and views[-1].value("motion_sync") is True
    m.toggle("motion_sync")
    rig.run()
    assert not rig.device.settings.motion_sync


def test_request_a_value(rig):
    m, views = rig.watch()
    assert m.request("profile", 3)
    rig.run()
    assert views[-1].settings.active_profile == 3
    assert ("info", "X2H V3 (1K dongle): profile = 3") in rig.log.lines


def test_result_callback(rig):
    m, views = rig.watch()
    results = []
    m.move("step", +1, on_result=results.append)
    rig.run()
    assert results == [True]
    rig.device.asleep = True
    m.move("step", +1, on_result=results.append)
    rig.run()
    assert results == [True, False]
    assert any(level == "error" for level, _ in rig.log.lines)


def test_failed_write_goes_back_to_the_last_reading(rig):
    m, views = rig.watch()
    rig.device.asleep = True
    m.move("step", +1)
    rig.run()
    assert views[-1].active == 2 and not views[-1].pending


def test_a_refused_value_reports_failure(rig):
    m, views = rig.watch()
    rig.device.ignore.add((0x01, 0x09))
    results = []
    m.move("polling", -1, on_result=results.append)
    rig.run()
    assert results == [False] and views[-1].value("polling") == 1000


def test_nothing_to_move_before_a_reading(rig):
    m = rig.registry.monitor("")
    assert not m.move("step", +1) and not m.toggle("ripple") and not m.request("polling", 500)
    assert not m.move("step", 0)


def test_unknown_mouse_cannot_move():
    unknown = Link(0x5402, 0x3414)
    rig = Rig(FakeDevice(make_device(unknown)))
    m, views = rig.watch()
    assert views[-1].dpi == 800  # still shown
    assert not m.move("step", +1) and not m.toggle("angle_snap")


def test_settings_a_mouse_does_not_have_cannot_move():
    wired = Link(0x1401, 0x1401)
    rig = Rig(FakeDevice(make_device(wired), make_settings(wired, lift_off_raw=(0, 0))))
    m, views = rig.watch()
    assert not m.move("sleep", +1) and not m.move("low_power", +1)
    assert m.move("lod", +1)


def test_asleep_keeps_the_last_reading_and_logs_once(rig):
    m, views = rig.watch()
    rig.device.asleep = True
    for _ in range(3):
        m.refresh()
        rig.run()
    assert views[-1].dpi == 800 and views[-1].asleep
    assert sum(1 for level, _ in rig.log.lines if level == "warning") == 1
    rig.device.asleep = False
    m.refresh()
    rig.run()
    assert not views[-1].asleep


def test_asleep_before_any_reading(rig):
    rig.device.asleep = True
    m, views = rig.watch()
    assert views[-1].settings is None and views[-1].error == "asleep"


def test_no_dongle_clears_the_view(rig):
    m, views = rig.watch()
    rig.gateway.devices.clear()
    m.refresh()
    rig.run()
    assert views[-1].settings is None and "no Pulsar dongle" in views[-1].error


def test_a_device_that_is_not_connected(rig):
    m, views = rig.watch("5403-3409-pdeadbeef00")
    assert views[-1].settings is None and "not connected" in views[-1].error


def test_the_mouse_button_shows_on_the_next_poll(rig):
    m, views = rig.watch()
    rig.device.apply(Write(0x05, 0x01, 0x02, 1, (3,)))
    rig.scheduler.intervals[POLL_KEY][1]()
    rig.run()
    assert views[-1].dpi == 1600


@pytest.mark.parametrize("outcome", ["ok", "asleep", "gone"])
def test_reads_while_writing_are_not_published(rig, outcome):
    m, views = rig.watch()
    m.move("step", +1)
    write = rig.jobs.pop(0)
    if outcome == "asleep":
        rig.device.asleep = True
    elif outcome == "gone":
        rig.gateway.fail = NoDongle("unplugged")
    m.refresh()
    rig.run()  # the refresh sees a write in progress and leaves the view alone
    assert views[-1].is_pending("step")
    rig.device.asleep, rig.gateway.fail = False, None
    write()
    assert views[-1].dpi == 1600 and not views[-1].pending


def test_list_devices():
    rig = Rig(FakeDevice(make_device(address=b"a")), FakeDevice(make_device(address=b"b")))
    got = []
    rig.registry.list_devices(got.append)
    rig.run()
    [devices] = got
    assert [d.name for d in devices] == ["X2H V3 (1K dongle) #1", "X2H V3 (1K dongle) #2"]


def test_list_devices_when_listing_fails(rig):
    rig.gateway.fail = NoDongle("hid library missing")
    got = []
    rig.registry.list_devices(got.append)
    rig.run()
    assert got == [[]] and ("warning", "cannot list devices: hid library missing") in rig.log.lines


def test_view_without_a_reading():
    v = View()
    assert v.value("polling") is None and v.choices("polling") == () and not v.can_change("step")
    assert v.dpi is None and v.percent is None and not v.charging and v.model is None and v.steps == ()


def test_view_values_and_pending():
    v = View(settings=make_settings(charging=True), pending=(("step", 4),))
    assert v.active == 4 and v.dpi == 3200 and v.is_pending("step") and not v.is_pending("polling")
    assert v.charging and v.model.short_name == "X2H V3" and v.value("polling") == 1000


def test_registry_defaults_and_start_thread():
    registry = MonitorRegistry(FakeGateway(FakeDevice()))
    assert registry.monitor("").poll_key == POLL_KEY and registry.monitor("x").poll_key == f"{POLL_KEY}:x"
    done = threading.Event()
    start_thread(done.set)
    assert done.wait(2)


def test_a_failing_subscriber_does_not_stop_the_writer_or_the_polling(rig):
    """A subscriber that raises (setImage on a closed socket) must not leave the writer marked as running."""
    m = rig.registry.monitor("")
    calls = []

    def failing(view):
        calls.append(view)
        if len(calls) == 3:  # the request's publish
            raise RuntimeError("send failed")

    m.subscribe("a", failing, rig.scheduler)
    rig.run()
    assert m.move("step", +1)
    rig.run()
    assert rig.writes(0x05, 0x01) == [3] and not m._writing
    assert any(kind == "error" and "send failed" in line for kind, line in rig.log.lines)
    m.refresh()
    rig.run()
    assert m.view().settings.active_step == 3  # polling goes on
    assert m.move("step", +1)
    rig.run()
    assert rig.writes(0x05, 0x01) == [3, 4]


def test_a_failing_result_callback_is_logged(rig):
    m, _ = rig.watch()

    def broken(ok):
        raise RuntimeError("alert failed")

    assert m.move("step", +1, on_result=broken)
    rig.run()
    assert not m._writing and rig.log.lines[-1][0] == "error" and "alert failed" in rig.log.lines[-1][1]


def test_the_writer_is_never_left_marked_as_running(rig):
    m, _ = rig.watch()

    class Exploding:
        def info(self, message):
            raise SystemError("the log is gone")

        warning = error = info

    m._log = Exploding()
    m.move("step", +1)
    with pytest.raises(SystemError):
        rig.run()
    assert not m._writing


def test_a_poll_that_read_before_a_change_does_not_overwrite_its_read_back(rig):
    m, _ = rig.watch()
    original = m._read
    raced = []

    def read():
        reading = original()  # the poll reads step 2...
        if not raced:
            raced.append(True)
            m.request("step", 3)  # ...then a change is asked for and written before the poll stores
            rig.jobs.pop()()
        return reading

    m._read = read
    m.refresh()
    rig.run()
    assert m.view().settings.active_step == 3


def test_a_failing_first_view_still_starts_the_polling(rig):
    m = rig.registry.monitor("")

    def boom(view):
        raise RuntimeError("setImage on a closed socket")

    m.subscribe("k1", boom, rig.scheduler)
    assert POLL_KEY in rig.scheduler.intervals and rig.log.lines[-1][0] == "error"
    rig.run()
    assert m.view().settings is not None


def test_a_writer_that_died_leaves_no_leftover_change(rig):
    m, _ = rig.watch()
    results = []

    class Exploding:
        def info(self, message):
            raise SystemError("the log is gone")

        warning = error = info

    def raising(ok):
        raise RuntimeError("alert failed too")

    good_log = m._log
    m._log = Exploding()
    m.request("polling", 500)  # written; then the log fails before anything else
    m.request("step", 3, on_result=raising)  # queued behind it
    m.request("debounce", 4, on_result=results.append)
    with pytest.raises(SystemError):
        rig.run()
    assert results == [False] and m.view().pending == () and m._pending == {}
    m._log = good_log
    assert m.move("step", -1)
    rig.run()
    assert rig.writes(0x05, 0x01) == [1]  # not the step 3 nobody asks for any more


def test_keys_stop_showing_changes_the_dead_writer_dropped(rig):
    m, views = rig.watch()

    class Exploding:
        def info(self, message):
            raise SystemError("the log is gone")

        warning = error = info

    def drawing_fails_too(view):
        if broken:
            raise RuntimeError("setImage on a closed socket")

    broken = []
    m.subscribe("other", drawing_fails_too, rig.scheduler)
    good_log = m._log
    m._log = Exploding()
    m.request("polling", 500)
    m.request("step", 3)
    broken.append(True)
    assert views[-1].is_pending("step")
    with pytest.raises(SystemError, match="the log is gone"):  # the original error is still raised
        rig.run()
    m._log = good_log
    assert views[-1].pending == () and not views[-1].is_pending("step")


def test_a_failing_key_and_a_failing_log_do_not_keep_the_view_from_the_keys_after_them(rig):
    """The failing key is subscribed first: the keys after it still see that the dead writer's changes are gone."""
    m = rig.registry.monitor("")
    broken, views = [], []

    def drawing_fails(view):
        if broken:
            raise RuntimeError("setImage on a closed socket")

    m.subscribe("first", drawing_fails, rig.scheduler)
    m.subscribe("k", views.append, rig.scheduler)
    rig.run()

    class Exploding:
        def info(self, message):
            raise SystemError("the log is gone")

        warning = error = info

    good_log = m._log
    m._log = Exploding()
    m.request("polling", 500)
    m.request("step", 3)
    broken.append(True)
    with pytest.raises(SystemError, match="the log is gone"):
        rig.run()
    m._log = good_log
    assert views[-1].pending == () and not views[-1].is_pending("step")

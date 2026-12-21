"""The plugin runtime (adapters/streamdock/runtime): dispatch, action output, timer, logger."""

import json
import logging
import sys
import threading

from pulsar_mouse.adapters.streamdock.runtime import logger as logger_module
from pulsar_mouse.adapters.streamdock.runtime.action import Action
from pulsar_mouse.adapters.streamdock.runtime.logger import Logger
from pulsar_mouse.adapters.streamdock.runtime.plugin import Plugin
from pulsar_mouse.adapters.streamdock.runtime.timer import Timer


class FakeWS:
    def __init__(self):
        self.sent = []

    def send(self, message):
        self.sent.append(json.loads(message))


class Recorder(Action):
    keep_alive_when_hidden = False

    def __init__(self, *args):
        super().__init__(*args)
        self.calls = []

    def on_appeared(self):
        self.calls.append(("appeared", self.controller, self.width, self.height))

    def on_key_down(self, payload):
        self.calls.append(("keyDown", payload))

    def on_dial_down(self, payload):
        self.calls.append(("dialDown", payload))

    def on_will_disappear(self):
        self.calls.append(("gone",))

    def on_delete_action(self, data):
        self.calls.append(("deleted",))


def make_plugin(factory=None):
    made = []

    def create(uuid, context, settings, plugin):
        if uuid.endswith("nope"):
            return None
        a = Recorder(uuid, context, settings, plugin)
        made.append(a)
        return a

    plugin = Plugin(0, "uuid", "registerPlugin", factory or create, connect=False)
    plugin.ws = FakeWS()
    return plugin, made


def test_register_on_open():
    plugin, _ = make_plugin()
    ws = FakeWS()
    plugin._on_open(ws, "registerPlugin")
    assert ws.sent == [{"event": "registerPlugin", "uuid": "uuid"}]


def test_dispatch_through_the_websocket_callbacks():
    plugin, made = make_plugin()
    app = plugin.ws
    plugin.ws = app
    message = {"event": "willAppear", "action": "x.key", "context": "c", "payload": {"controller": "Keypad"}}
    plugin.handle(message)
    plugin.handle(message)  # a second willAppear for the same context is ignored
    plugin.handle({"event": "keyDown", "context": "c", "payload": {"a": 1}})
    plugin.handle({"event": "dialDown", "context": "c"})
    plugin.handle({"event": "keyDown", "context": "unknown"})
    plugin.handle({"event": "willDisappear", "context": "c"})
    assert len(made) == 1 and made[0].calls == [
        ("appeared", "Keypad", None, None),
        ("keyDown", {"a": 1}),
        ("dialDown", {}),
        ("gone",),
    ]
    assert plugin.actions == {}


def test_kept_alive_actions_and_deletion():
    plugin, made = make_plugin()
    Recorder.keep_alive_when_hidden = True
    try:
        plugin.handle({"event": "willAppear", "action": "x.key", "context": "c", "payload": {"width": 72}})
        plugin.handle({"event": "willDisappear", "context": "c"})
        assert "c" in plugin.actions
        plugin.handle({"event": "deleteAction", "context": "c"})
        assert plugin.actions == {} and made[0].calls[-1] == ("deleted",)
    finally:
        Recorder.keep_alive_when_hidden = False


def test_unknown_actions_and_settings():
    plugin, made = make_plugin()
    plugin.handle({"event": "willAppear", "action": "x.nope", "context": "c", "payload": {}})
    assert plugin.actions == {}
    plugin.handle({"event": "willAppear", "action": "x.key", "context": "d", "payload": {"settings": {"a": 1}}})
    plugin.handle({"event": "didReceiveSettings", "context": "d", "payload": {"settings": {"b": 2}}})
    plugin.handle({"event": "didReceiveSettings", "context": "d", "payload": {}})
    assert made[0].settings == {}


def test_websocket_callbacks_parse_and_log(monkeypatch):
    errors = []
    monkeypatch.setattr(Logger, "error", classmethod(lambda cls, m: errors.append(m)))
    plugin = Plugin(0, "uuid", "registerPlugin", lambda *a: None, connect=False)
    plugin.ws.on_message(plugin.ws, json.dumps({"event": "willAppear", "action": "x", "context": "c"}))
    plugin.ws.on_error(plugin.ws, "boom")
    assert any("unknown action" in e for e in errors) and any("boom" in e for e in errors)


def test_connect_starts_the_websocket_thread(monkeypatch):
    started = threading.Event()
    import websocket

    monkeypatch.setattr(websocket.WebSocketApp, "run_forever", lambda self: started.set())
    Plugin(0, "uuid", "registerPlugin", lambda *a: None, connect=True)
    assert started.wait(2)


def test_action_output():
    plugin, _ = make_plugin()
    a = Action("x.key", "c", None, plugin)
    a.set_image("data:x")
    a.set_title("t")
    a.set_state(1)
    a.set_settings({"k": "v"})
    a.show_ok()
    a.show_alert()
    a.send_to_property_inspector({"devices": []})
    for handler in (a.on_key_down, a.on_key_up, a.on_dial_down, a.on_dial_up, a.on_dial_rotate, a.on_send_to_plugin):
        handler({})
    a.on_appeared()
    a.on_will_disappear()
    a.on_delete_action({})
    a.on_did_receive_settings(None)
    events = [m["event"] for m in plugin.ws.sent]
    assert events == [
        "setImage",
        "setTitle",
        "setState",
        "setSettings",
        "showOk",
        "showAlert",
        "sendToPropertyInspector",
    ]
    assert a.settings == {} and plugin.ws.sent[-1]["action"] == "x.key"


def test_action_without_a_connection_sends_nothing():
    class NoWS:
        ws = None

    Action("x", "c", {}, NoWS()).show_alert()


def test_timer_runs_repeats_and_survives_a_failing_callback(monkeypatch):
    errors = []
    monkeypatch.setattr(Logger, "error", classmethod(lambda cls, m: errors.append(m)))
    timer = Timer(tick=0.005)
    ran = threading.Event()
    timer.set_interval("boom", 1, lambda: 1 / 0)
    timer.set_interval("ok", 1, ran.set)
    assert ran.wait(2)
    timer.clear_interval("ok")
    timer.clear_interval("boom")
    timer.clear_interval("never set")
    assert any("timer boom" in e for e in errors)


def test_logger_writes_to_the_plugin_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(logger_module, "_log_dir", lambda: str(tmp_path / "logs"))
    monkeypatch.setattr(Logger, "_logger", None)
    named = logging.getLogger("PulsarMouse")
    old = named.handlers[:]
    named.handlers.clear()
    try:
        Logger.info("hello")
        Logger.warning("careful")
        Logger.error("bad")
        for h in named.handlers:
            h.flush()
        text = (tmp_path / "logs" / "plugin.log").read_text(encoding="utf-8")
        assert "hello" in text and "careful" in text and "bad" in text
        assert logger_module._build() is named  # built once: the same handlers
    finally:
        for h in named.handlers:
            h.close()
        named.handlers[:] = old
        monkeypatch.setattr(Logger, "_logger", None)


def test_logger_without_a_console_or_a_writable_folder(tmp_path, monkeypatch):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    monkeypatch.setattr(logger_module, "_log_dir", lambda: str(blocked / "logs"))
    monkeypatch.setattr(sys, "stderr", None)
    named = logging.getLogger("PulsarMouse")
    old = named.handlers[:]
    named.handlers.clear()
    try:
        logger = logger_module._build()
        assert logger.handlers == []
    finally:
        named.handlers[:] = old


def test_log_folder_next_to_the_executable(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "PulsarMouse.exe"))
    assert logger_module._log_dir() == str(tmp_path / "logs")
    monkeypatch.delattr(sys, "frozen")
    assert logger_module._log_dir().endswith("logs")


def test_the_plugin_knows_when_the_connection_ended(monkeypatch):
    """A refused or closed connection ends run_forever, whether or not on_close was called."""
    import websocket

    monkeypatch.setattr(websocket.WebSocketApp, "run_forever", lambda self: None)  # refused at once
    plugin = Plugin(0, "uuid", "registerPlugin", lambda *a: None, connect=True)
    assert plugin.stopped.wait(2)


def test_on_close_is_set_before_connecting(monkeypatch):
    import websocket

    seen = []
    monkeypatch.setattr(websocket.WebSocketApp, "run_forever", lambda self: seen.append(self.on_close))
    plugin = Plugin(0, "uuid", "registerPlugin", lambda *a: None, connect=True)
    assert plugin.stopped.wait(2) and seen and seen[0] is not None
    other = Plugin(0, "uuid", "registerPlugin", lambda *a: None, connect=False)
    other.ws.on_close(other.ws, 1000, "bye")
    assert other.stopped.is_set()

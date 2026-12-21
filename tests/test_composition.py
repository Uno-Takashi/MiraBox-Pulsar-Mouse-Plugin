"""The composition roots: the library facade (pulsar_mouse, library) and the plugin (pulsar_mouse.main)."""

import threading

import pulsar_mouse
from pulsar_mouse import main as plugin_main
from pulsar_mouse.adapters.hid.gateway import HidGateway
from pulsar_mouse.adapters.simulator import SimulatedBus
from pulsar_mouse.adapters.streamdock.runtime.plugin import Plugin


def test_the_public_api():
    for name in ("discover", "open_device", "Mouse", "Settings", "DeviceInfo", "NoDongle", "MODELS", "resolve"):
        assert name in pulsar_mouse.__all__ and hasattr(pulsar_mouse, name)
    bus = SimulatedBus.single()
    [info] = pulsar_mouse.discover(bus)
    mouse = pulsar_mouse.open_device(info.id, bus)
    assert isinstance(mouse, pulsar_mouse.Mouse) and isinstance(mouse.gateway, HidGateway)


def test_build_plugin_wires_the_registry_into_the_actions():
    bus = SimulatedBus.single()
    plugin = plugin_main.build_plugin(0, "uuid", "registerPlugin", backend=bus, connect=False)
    assert isinstance(plugin, Plugin)
    action = plugin._create_action("com.unotakashi.pulsarmouse.knob", "k", {}, plugin)
    assert action.registry.gateway.backend is bus
    assert plugin._create_action("com.unotakashi.pulsarmouse.nope", "x", {}, plugin) is None


def test_parse_args():
    args = plugin_main.parse_args(["-port", "1", "-pluginUUID", "u", "-registerEvent", "r", "-info", "{}"])
    assert (args.port, args.pluginUUID, args.registerEvent) == (1, "u", "r")


def test_main_runs_until_the_connection_closes(monkeypatch):
    built = []

    class FakePlugin:
        stopped = threading.Event()

    FakePlugin.stopped.set()  # Stream Dock closes the connection at once

    def fake_build(port, uuid, event, backend=None, connect=True):
        built.append((port, uuid, event))
        return FakePlugin()

    monkeypatch.setattr(plugin_main, "build_plugin", fake_build)
    plugin_main.main(["-port", "5", "-pluginUUID", "u", "-registerEvent", "r", "-info", "{}"], startup_delay=0)
    assert built == [(5, "u", "r")]


def test_main_ends_when_the_connection_is_refused_before_it_is_watched(monkeypatch):
    """Stream Dock refuses (or drops) the connection before main() could set a close handler."""
    import websocket

    monkeypatch.setattr(websocket.WebSocketApp, "run_forever", lambda self: None)
    monkeypatch.setenv("PULSAR_MOUSE_SIMULATOR", "1")
    t = threading.Thread(
        target=plugin_main.main,
        args=(["-port", "1", "-pluginUUID", "u", "-registerEvent", "r", "-info", "{}"],),
        kwargs={"startup_delay": 0},
        daemon=True,
    )
    t.start()
    t.join(5)
    assert not t.is_alive()


def test_only_known_scenario_names_turn_the_simulator_on():
    from pulsar_mouse import library
    from pulsar_mouse.adapters.hid.gateway import HidapiBackend

    for off in ("", "0", "false", "no", " OFF "):
        assert isinstance(library.default_backend({library.SIMULATOR_ENV: off}), HidapiBackend), off
    for on in ("1", "multi", " Multi "):
        assert isinstance(library.default_backend({library.SIMULATOR_ENV: on}), SimulatedBus), on


def test_an_unknown_simulator_value_is_refused_rather_than_using_the_real_hardware():
    import pytest

    from pulsar_mouse import library

    for typo in ("true", "mutli", "yes", "single"):
        with pytest.raises(library.SimulatorSetting, match=typo):
            library.default_backend({library.SIMULATOR_ENV: typo})


def test_the_plugin_refuses_to_start_with_an_unknown_simulator_value(monkeypatch):
    import pytest

    errors = []
    monkeypatch.setenv("PULSAR_MOUSE_SIMULATOR", "mutli")
    monkeypatch.setattr(plugin_main.Logger, "error", classmethod(lambda cls, m: errors.append(m)))
    monkeypatch.setattr(plugin_main, "Plugin", lambda *a, **k: pytest.fail("connected anyway"))
    with pytest.raises(SystemExit) as e:
        plugin_main.main(["-port", "1", "-pluginUUID", "u", "-registerEvent", "r", "-info", "{}"], startup_delay=0)
    assert e.value.code == 2 and "mutli" in errors[0]

"""The composition roots: the library facade (pulsar_mouse, library) and the plugin (pulsar_mouse.main)."""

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

    class WS:
        def __setattr__(self, name, value):
            object.__setattr__(self, name, value)
            if name == "on_close":
                value(self, 1000, "bye")  # Stream Dock closes the connection at once

    class FakePlugin:
        ws = WS()

    def fake_build(port, uuid, event, backend=None, connect=True):
        built.append((port, uuid, event))
        return FakePlugin()

    monkeypatch.setattr(plugin_main, "build_plugin", fake_build)
    plugin_main.main(["-port", "5", "-pluginUUID", "u", "-registerEvent", "r", "-info", "{}"], startup_delay=0)
    assert built == [(5, "u", "r")]

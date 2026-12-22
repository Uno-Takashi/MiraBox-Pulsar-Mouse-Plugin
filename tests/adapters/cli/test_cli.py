"""The command line (adapters/cli/app.py): in-process on simulated devices, and as a subprocess with --simulator."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pulsar_mouse._version import VERSION
from pulsar_mouse.adapters.cli import app
from pulsar_mouse.adapters.simulator import SimulatedBus, SimulatedCable, SimulatedDongle, SimulatedMouse, multi_bus
from pulsar_mouse.domain.errors import InvalidValue

ROOT = Path(__file__).resolve().parents[3]


def run(argv, backend=None):
    out, err = io.StringIO(), io.StringIO()
    code = app.main(argv, out, err, backend if backend is not None else SimulatedBus.single())
    return code, out.getvalue(), err.getvalue()


# --- list ---


def test_list():
    code, out, _ = run(["list"])
    assert code == 0 and out.strip().endswith("X2H V3 (1K dongle)") and out.startswith("5402-3403-p")


def test_list_json_with_several_devices():
    code, out, _ = run(["list", "--json"], multi_bus())
    listed = json.loads(out)
    assert code == 0 and [d["connection"] for d in listed] == ["1K dongle", "8K dongle", "cable", "cable"]
    assert listed[2]["aliases"] and listed[0]["mouse_pid"] == 0x3403 and listed[0]["link_pid"] == 0x5402


def test_list_nothing_plugged_in():
    assert run(["list"], SimulatedBus())[0] == app.EXIT_NO_DEVICE
    code, out, _ = run(["list", "--json"], SimulatedBus())
    assert code == app.EXIT_NO_DEVICE and json.loads(out) == []  # the same exit code as the plain list


# --- status ---


def test_status_text():
    code, out, _ = run(["status"])
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("X2H V3 (1K dongle)  5402-3403-p")
    text = "\n".join(lines)
    for part in ("64 %", "1 of 6", "800 DPI (step 2 of 4: 400, 800, 1600, 3200)", "1000 Hz", "1 mm", "1 min"):
        assert part in text
    assert "dongle LED" not in text


def test_status_of_another_profile_and_device():
    bus = multi_bus()
    devices = json.loads(run(["list", "--json"], bus)[1])
    xlite = devices[1]["id"]
    code, out, _ = run(["status", "--device", xlite, "--profile", "2"], bus)
    assert code == 0 and "showing profile 2" in out and "dongle LED   connection status" in out
    assert "8000 Hz" in out and "0.7 mm" in out


def test_status_of_a_wired_mouse_and_odd_values():
    mouse = SimulatedMouse(0x1401, steps=(400, 800), active=1)
    mouse.current.steps = [(400, 300), (800, 800)]
    mouse.polling = 0x03
    mouse.profiles[1].lod = (7, 0)
    mouse.charging = True
    code, out, _ = run(["status"], SimulatedBus(SimulatedCable(mouse)))
    assert code == 0
    for part in ("none (wired only)", "400x300", "unknown code 0x03", "unknown (07 00)", "none (no battery)"):
        assert part in out


def test_status_charging():
    code, out, _ = run(["status"], SimulatedBus.single(charging=True, sleep_seconds=90))
    assert "64 % (charging)" in out and "1 min 30 s" in out


def test_status_json():
    code, out, _ = run(["status", "--json"])
    s = json.loads(out)
    assert code == 0 and s["device"]["model"] == "Pulsar X2H V3" and s["dpi"] == 800 and s["polling_hz"] == 1000
    assert s["led_color"] == "#ffffff" and s["led_effect"] == "steady" and s["steps"] == [400, 800, 1600, 3200]


def test_status_json_of_an_unknown_mouse():
    s = json.loads(run(["status", "--json"], SimulatedBus.single(pid=0x3414))[1])
    assert s["device"]["model"] is None and s["device"]["name"] == "unknown mouse 0x3414 (1K dongle)"


# --- set ---


@pytest.mark.parametrize(
    "argv, printed, check",
    [
        (["dpi-step", "4"], "step 4 (3200 DPI)", lambda m: m.active == 4),
        (["profile", "3"], "3 of 6", lambda m: m.profile == 3),
        (["dpi", "1230"], "1230 DPI", lambda m: m.steps[1] == 1230),
        (["dpi", "6400dpi", "--step", "4"], "6400", lambda m: m.steps[3] == 6400),
        (["dpi-steps", "400,800", "--active", "1"], "step 1 of 2", lambda m: m.steps == [400, 800]),
        (["polling", "500Hz"], "500 Hz", lambda m: m.polling == 0x04),
        (["lod", "0.7mm"], "0.7 mm", lambda m: m.lift_off == 7),
        (["motion-sync", "on"], "on", lambda m: m.motion_sync),
        (["angle-snap", "yes"], "on", lambda m: m.angle_snap),
        (["ripple", "1"], "on", lambda m: m.ripple),
        (["debounce", "8ms"], "8 ms", lambda m: m.debounce == 8),
        (["sleep", "5min"], "5 min", lambda m: m.sleep_seconds == 300),
        (["sleep", "45s"], "45 s", lambda m: m.sleep_seconds == 45),
        (["low-power", "25%"], "25 %", lambda m: m.low_power == 25),
        (["led-effect", "breathing", "--speed", "70"], "breathing", lambda m: m.current.led_speed == 70),
        (["led-effect", "0"], "off", lambda m: m.current.led_effect == 0),
        (["led-brightness", "40"], "brightness 40", lambda m: m.current.led_brightness == 40),
        (["led-color", "#0a0adc"], "#0a0adc", lambda m: m.current.colors[2] == (10, 10, 220)),
        (["led-color", "1, 2, 3"], "#010203", lambda m: m.current.colors[1] == (1, 2, 3)),
        (["dpi-step", "1", "--profile", "2"], "step 1", lambda m: m.profiles[2].active == 1),
    ],
)
def test_set(argv, printed, check):
    bus = SimulatedBus.single()
    code, out, err = run(["set", *argv], bus)
    assert code == 0, err
    assert printed in out and out.startswith(argv[0] + ":") and check(bus.mouse)


@pytest.mark.parametrize("mode, want", [("battery", 2), ("connection", 1), ("2", 2)])
def test_set_the_dongle_led(mode, want):
    dongle = SimulatedDongle(SimulatedMouse(0x3401), link_pid=0x5403)
    dongle.leds[1] = 3 - want
    code, out, _ = run(["set", "dongle-led", mode], SimulatedBus(dongle))
    assert code == 0 and dongle.leds[1] == want and "dongle-led:" in out


@pytest.mark.parametrize(
    "argv, code, message",
    [
        (["set", "polling", "8000"], app.EXIT_INVALID, "not offered on the 1K dongle"),
        (["set", "polling", "fast"], app.EXIT_INVALID, "not a number of hz"),
        (["set", "motion-sync", "maybe"], app.EXIT_INVALID, "on or off"),
        (["set", "led-color", "blue"], app.EXIT_INVALID, "RRGGBB"),
        (["set", "led-effect", "disco"], app.EXIT_INVALID, "not a number"),
        (["set", "dongle-led", "2"], app.EXIT_NOT_SUPPORTED, "status LED"),
        (["status", "--device", "5403-3409-pdeadbeef00"], app.EXIT_NO_DEVICE, "not connected"),
    ],
)
def test_errors(argv, code, message):
    got, out, err = run(argv)
    assert got == code and message in err and out == ""


def test_error_when_asleep():
    code, _, err = run(["status"], SimulatedBus.single(asleep=True))
    assert code == app.EXIT_ASLEEP and "move it" in err


def test_error_when_nothing_is_plugged_in():
    code, _, err = run(["status"], SimulatedBus())
    assert code == app.EXIT_NO_DEVICE and "no Pulsar dongle" in err


def test_error_on_a_wired_mouse_and_an_unknown_mouse():
    assert (
        run(["set", "sleep", "60"], SimulatedBus(SimulatedCable(SimulatedMouse(0x1401))))[0] == app.EXIT_NOT_SUPPORTED
    )
    assert run(["set", "dpi-step", "1"], SimulatedBus.single(pid=0x3414))[0] == app.EXIT_NOT_SUPPORTED


def test_error_when_the_mouse_does_not_take_it():
    bus = SimulatedBus.single()
    bus.mouse.ignore.add((0x01, 0x09))
    code, _, err = run(["set", "polling", "250"], bus)
    assert code == app.EXIT_VERIFY and "read back" in err


def test_usage_errors_exit_2(capsys):
    for argv in ([], ["set", "factory-reset", "1"], ["set", "polling"]):
        with pytest.raises(SystemExit) as e:
            app.main(argv, io.StringIO(), io.StringIO(), SimulatedBus.single())
        assert e.value.code == app.EXIT_USAGE


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        app.main(["--version"])
    assert e.value.code == 0 and capsys.readouterr().out.strip() == f"pulsar-mouse {VERSION}"


def test_simulator_flag_and_environment(monkeypatch, capsys):
    monkeypatch.delenv("PULSAR_MOUSE_SIMULATOR", raising=False)
    assert app.main(["--simulator", "list"]) == 0
    assert "X2H V3 (1K dongle)" in capsys.readouterr().out
    monkeypatch.setenv("PULSAR_MOUSE_SIMULATOR", "multi")
    assert app.main(["--simulator", "list"]) == 0
    assert "Xlite V3 Wired (cable)" in capsys.readouterr().out
    assert app.main(["list"]) == 0  # the environment alone selects the simulator too


def test_without_the_simulator_the_real_backend_is_used(monkeypatch, capsys):
    monkeypatch.delenv("PULSAR_MOUSE_SIMULATOR", raising=False)
    from pulsar_mouse import library

    monkeypatch.setattr(library, "HidapiBackend", lambda: SimulatedBus())
    assert app.main(["list"]) == app.EXIT_NO_DEVICE


def test_run_exits_with_the_code(monkeypatch):
    monkeypatch.setattr(app, "main", lambda: 3)
    with pytest.raises(SystemExit) as e:
        app.run()
    assert e.value.code == 3


def test_value_parsers():
    assert app._color("FF0080") == (255, 0, 128)
    assert app._steps("400 800,1600") == [400, 800, 1600]
    assert app._seconds("2min") == 120 and app._seconds("30") == 30
    assert app._effect("Steady") == 1 and app._dongle_led("status") == 1
    with pytest.raises(InvalidValue):
        app._number("x", "")
    with pytest.raises(KeyError):
        app.value_text(None, "nope")


def test_every_library_setting_has_a_command_line_name():
    from pulsar_mouse.domain.writes import SETTINGS

    assert {library_name for library_name, _, _ in app.SETTINGS.values()} == set(SETTINGS)


def test_as_a_subprocess():
    def cli(*args):
        return subprocess.run(
            [sys.executable, "cli.py", "--simulator", *args], cwd=ROOT, capture_output=True, text=True, timeout=60
        )

    listed = cli("list", "--json")
    assert listed.returncode == 0 and json.loads(listed.stdout)[0]["name"] == "X2H V3 (1K dongle)"
    done = cli("set", "polling", "250")
    assert done.returncode == 0 and done.stdout.strip() == "polling: 250 Hz"
    refused = cli("set", "lod", "1.5")
    assert refused.returncode == app.EXIT_INVALID and "invalid value" in refused.stderr
    version = subprocess.run([sys.executable, "cli.py", "--version"], cwd=ROOT, capture_output=True, text=True)
    assert version.stdout.strip() == f"pulsar-mouse {VERSION}"


def test_simulator_always_simulates_whatever_was_exported(monkeypatch):
    for exported in ("0", "false", "multi", "anything"):
        monkeypatch.setenv("PULSAR_MOUSE_SIMULATOR", exported)
        out = io.StringIO()
        assert app.main(["--simulator", "list"], out, io.StringIO()) == 0, exported
        assert "dongle" in out.getvalue()


def test_an_unknown_simulator_value_is_a_usage_error(monkeypatch):
    monkeypatch.setenv("PULSAR_MOUSE_SIMULATOR", "mutli")
    err = io.StringIO()
    assert app.main(["status"], io.StringIO(), err) == app.EXIT_USAGE
    assert "PULSAR_MOUSE_SIMULATOR" in err.getvalue() and "mutli" in err.getvalue()

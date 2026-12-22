"""`pulsar-mouse`: the command line. A second composition root: the same use cases as the plugin, wired to
the HID gateway over hidapi (or the simulator with --simulator / PULSAR_MOUSE_SIMULATOR).

    pulsar-mouse list [--json]
    pulsar-mouse status [--device ID] [--profile N] [--json]
    pulsar-mouse set [--device ID] <setting> <value> [--profile N] [--step N] [--active N] [--speed N]
    pulsar-mouse --simulator ...              try it without a mouse (PULSAR_MOUSE_SIMULATOR=multi: several)
    pulsar-mouse --version

Exit codes: 0 done, 1 unexpected error, 2 usage, 3 no device, 4 mouse asleep / no answer, 5 not supported,
6 invalid value, 7 the mouse did not take the value.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from typing import Any, TextIO

from ..._version import VERSION
from ...application import use_cases
from ...domain.errors import (
    InvalidValue,
    MouseAsleep,
    MouseChanged,
    NoDongle,
    NotSupported,
    PulsarError,
    VerifyFailed,
)
from ...domain.models import DONGLE_LED_MODES, LED_EFFECTS
from ...domain.settings import Settings
from ..hid.gateway import HidBackend, HidGateway

PROG = "pulsar-mouse"
EXIT_ERROR, EXIT_USAGE, EXIT_NO_DEVICE, EXIT_ASLEEP, EXIT_NOT_SUPPORTED, EXIT_INVALID, EXIT_VERIFY = 1, 2, 3, 4, 5, 6, 7


# --- parsing values ---------------------------------------------------------------------------------------


def _number(text: str, unit: str, cast: Callable[[str], Any] = int) -> Any:
    """`text` as a number, with an optional unit suffix ("1000", "1000hz", "0.7 mm")."""
    t = text.strip().lower().replace(" ", "")
    if unit and t.endswith(unit):
        t = t[: -len(unit)]
    try:
        return cast(t)
    except ValueError:
        raise InvalidValue(f"{text!r} is not a number{' of ' + unit if unit else ''}") from None


def _switch(text: str) -> bool:
    t = text.strip().lower()
    if t in ("on", "1", "true", "yes"):
        return True
    if t in ("off", "0", "false", "no"):
        return False
    raise InvalidValue(f"{text!r}: on or off")


def _seconds(text: str) -> int:
    t = text.strip().lower().replace(" ", "")
    if t.endswith("min"):
        return _number(t[:-3], "") * 60
    return _number(t, "s")


def _effect(text: str) -> int:
    names = {name: code for code, name in LED_EFFECTS.items()}
    t = text.strip().lower()
    return names[t] if t in names else _number(t, "")


def _dongle_led(text: str) -> int:
    t = text.strip().lower()
    if t in ("connection", "status", "connection-status"):
        return 1
    if t in ("battery", "battery-warning"):
        return 2
    return _number(t, "")


def _color(text: str) -> tuple[int, ...]:
    t = text.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", t):
        return tuple(int(t[i : i + 2], 16) for i in (0, 2, 4))
    parts = [p for p in re.split(r"[,\s]+", t) if p]
    if len(parts) == 3:
        return tuple(_number(p, "") for p in parts)
    raise InvalidValue(f"{text!r}: a colour as RRGGBB or R,G,B")


def _steps(text: str) -> list[int]:
    return [_number(p, "") for p in re.split(r"[,\s]+", text.strip()) if p]


# CLI name -> (the setting's name in the library, how to read the value, what the value means)
SETTINGS: dict[str, tuple[str, Callable[[str], Any], str]] = {
    "dpi-step": ("step", lambda v: _number(v, ""), "the active DPI step, 1-based"),
    "profile": ("profile", lambda v: _number(v, ""), "the active profile, 1..profile count"),
    "dpi": ("dpi", lambda v: _number(v, "dpi"), "the DPI of the active step (or --step N)"),
    "dpi-steps": ("dpi_steps", _steps, 'the whole DPI table, e.g. "400,800,1600" (--active N)'),
    "polling": ("polling", lambda v: _number(v, "hz"), "polling rate in Hz: 125..1000, up to 8000 on 8K"),
    "lod": ("lod", lambda v: _number(v, "mm", float), "lift-off distance in mm: 0.7, 1 or 2"),
    "motion-sync": ("motion_sync", _switch, "on or off"),
    "angle-snap": ("angle_snap", _switch, "on or off"),
    "ripple": ("ripple", _switch, "on or off"),
    "debounce": ("debounce", lambda v: _number(v, "ms"), "button debounce in ms: 0..15 (0..20 on the Xlite v4)"),
    "sleep": ("sleep", _seconds, "idle time before sleeping: 30..900 s (or e.g. 5min)"),
    "low-power": ("low_power", lambda v: _number(v, "%"), "battery percent for power saving: 0..100"),
    "led-effect": ("led_effect", _effect, "off, steady or breathing (--speed 0..100)"),
    "led-brightness": ("led_brightness", lambda v: _number(v, ""), "LED brightness 0..255"),
    "led-color": ("led_color", _color, "LED colour of every DPI step: RRGGBB or R,G,B"),
    "dongle-led": ("dongle_led", _dongle_led, "8K dongle status LED: connection or battery"),
}


# --- formatting -------------------------------------------------------------------------------------------


def _onoff(value: bool) -> str:
    return "on" if value else "off"


def _sleep_text(seconds: int) -> str:
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min" + (f" {seconds % 60} s" if seconds % 60 else "")


def value_text(s: Settings, setting: str) -> str:
    """One setting of a reading, for people."""
    if setting == "step":
        return f"step {s.active_step} ({s.dpi} DPI)"
    if setting == "profile":
        return f"{s.active_profile} of {s.profile_count}"
    if setting in ("dpi", "dpi_steps"):
        steps = ", ".join(str(x) if x == y else f"{x}x{y}" for x, y in zip(s.steps, s.steps_y, strict=True))
        return f"{s.dpi} DPI (step {s.active_step} of {len(s.steps)}: {steps})"
    if setting == "polling":
        return f"{s.polling_hz} Hz" if s.polling_hz else f"unknown code 0x{s.polling_code:02x}"
    if setting == "lod":
        return (
            f"{s.lift_off_mm:g} mm"
            if s.lift_off_mm is not None
            else f"unknown ({s.lift_off_raw[0]:02x} {s.lift_off_raw[1]:02x})"
        )
    if setting in ("motion_sync", "angle_snap", "ripple"):
        return _onoff(getattr(s, setting))
    if setting == "debounce":
        return f"{s.debounce_ms} ms"
    if setting == "sleep":
        return "none (no battery)" if s.sleep_seconds is None else _sleep_text(s.sleep_seconds)
    if setting == "low_power":
        return "none (no battery)" if s.low_power is None else f"{s.low_power} %"
    if setting in ("led_effect", "led_brightness", "led_color"):
        r, g, b = s.led_color
        effect = LED_EFFECTS.get(s.led_effect, str(s.led_effect))
        return f"{effect}, brightness {s.led_brightness}, speed {s.led_speed}, colour #{r:02x}{g:02x}{b:02x}"
    if setting == "dongle_led":
        return "none" if s.dongle_led is None else DONGLE_LED_MODES.get(s.dongle_led, str(s.dongle_led))
    raise KeyError(setting)


def status_lines(reading: use_cases.Reading) -> list[str]:
    s = reading.settings
    battery = "none (wired only)" if s.battery is None else f"{s.battery} %" + (" (charging)" if s.charging else "")
    rows = [
        ("battery", battery),
        (
            "profile",
            value_text(s, "profile") + (f" (showing profile {s.profile})" if s.profile != s.active_profile else ""),
        ),
        ("DPI", value_text(s, "dpi")),
        ("polling", value_text(s, "polling")),
        ("lift-off", value_text(s, "lod")),
        ("motion sync", value_text(s, "motion_sync")),
        ("angle snap", value_text(s, "angle_snap")),
        ("ripple", value_text(s, "ripple")),
        ("debounce", value_text(s, "debounce")),
        ("sleep", value_text(s, "sleep")),
        ("low power", value_text(s, "low_power")),
        ("LED", value_text(s, "led_effect")),
    ]
    if s.link.has_status_led:
        rows.append(("dongle LED", value_text(s, "dongle_led")))
    return [f"{reading.device.name}  {reading.device.id}"] + [f"  {k:<12} {v}" for k, v in rows]


def status_json(reading: use_cases.Reading) -> dict[str, Any]:
    s, d = reading.settings, reading.device
    return {
        "device": {
            "id": d.id,
            "name": d.name,
            "connection": d.link.connection,
            "link_pid": d.link.link_pid,
            "mouse_pid": d.link.mouse_pid,
            "model": s.model.name if s.model else None,
        },
        "battery": s.battery,
        "charging": s.charging,
        "profile": s.profile,
        "active_profile": s.active_profile,
        "profile_count": s.profile_count,
        "dpi": s.dpi,
        "active_step": s.active_step,
        "steps": list(s.steps),
        "steps_y": list(s.steps_y),
        "polling_hz": s.polling_hz,
        "lift_off_mm": s.lift_off_mm,
        "motion_sync": s.motion_sync,
        "angle_snap": s.angle_snap,
        "ripple": s.ripple,
        "debounce_ms": s.debounce_ms,
        "sleep_seconds": s.sleep_seconds,
        "low_power": s.low_power,
        "led_effect": LED_EFFECTS.get(s.led_effect, s.led_effect),
        "led_brightness": s.led_brightness,
        "led_speed": s.led_speed,
        "led_color": "#{:02x}{:02x}{:02x}".format(*s.led_color),
        "dongle_led": s.dongle_led,
    }


# --- commands ---------------------------------------------------------------------------------------------


def cmd_list(gateway: HidGateway, args: argparse.Namespace, out: TextIO) -> int:
    devices = use_cases.list_devices(gateway)
    if args.json:
        listed = [
            {
                "id": d.id,
                "name": d.name,
                "connection": d.connection,
                "link_pid": d.link_pid,
                "mouse_pid": d.mouse_pid,
                "aliases": list(d.aliases),
            }
            for d in devices
        ]
        print(json.dumps(listed, indent=2), file=out)
        return 0 if devices else EXIT_NO_DEVICE
    if not devices:
        print("no Pulsar dongle or cabled Pulsar mouse found", file=out)
        return EXIT_NO_DEVICE
    for d in devices:
        print(f"{d.id}  {d.name}", file=out)
    return 0


def cmd_status(gateway: HidGateway, args: argparse.Namespace, out: TextIO) -> int:
    device = use_cases.find_device(gateway, args.device)
    reading = use_cases.Reading(device, use_cases.read_settings(gateway, device, args.profile))
    if args.json:
        print(json.dumps(status_json(reading), indent=2), file=out)
    else:
        print("\n".join(status_lines(reading)), file=out)
    return 0


def cmd_set(gateway: HidGateway, args: argparse.Namespace, out: TextIO) -> int:
    setting, parse, _ = SETTINGS[args.setting]
    value = parse(args.value)
    device = use_cases.find_device(gateway, args.device)
    options = {"profile": args.profile, "step": args.step, "active": args.active, "speed": args.speed}
    after = use_cases.change_setting(gateway, device, setting, value, **options)
    print(f"{args.setting}: {value_text(after, setting)}", file=out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    settings_help = "\n".join(f"  {name:<15} {about}" for name, (_, _, about) in SETTINGS.items())
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Read and change the settings of Pulsar mice (Pulsar Fusion 1.0.5.4 protocol) over USB.",
        epilog="exit codes: 0 done, 2 usage, 3 no device, 4 asleep, 5 not supported, 6 invalid value, 7 not taken",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {VERSION}")
    parser.add_argument(
        "--simulator",
        action="store_true",
        help="simulated devices instead of USB (one X2H V3; PULSAR_MOUSE_SIMULATOR=multi for several)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="the connected dongles and cabled mice")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(run=cmd_list)

    p = sub.add_parser("status", help="battery and every setting of one device")
    p.add_argument("--device", default="", help="a device id from `list` (default: the first device)")
    p.add_argument("--profile", type=int, help="read this profile instead of the active one")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(run=cmd_status)

    p = sub.add_parser(
        "set",
        help="change one setting (checked, written, read back)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="settings:\n" + settings_help,
    )
    p.add_argument("setting", choices=list(SETTINGS), metavar="setting", help="see the list below")
    p.add_argument("value")
    p.add_argument("--device", default="", help="a device id from `list` (default: the first device)")
    p.add_argument("--profile", type=int, help="change this profile (per-profile settings) instead of the active one")
    p.add_argument("--step", type=int, help="dpi: the step to change (default: the active one)")
    p.add_argument("--active", type=int, help="dpi-steps: the active step afterwards")
    p.add_argument("--speed", type=int, help="led-effect: breathing speed 0..100")
    p.set_defaults(run=cmd_set)
    return parser


def _error(err: TextIO, message: str, code: int) -> int:
    print(f"{PROG}: {message}", file=err)
    return code


def main(
    argv: Sequence[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    backend: HidBackend | None = None,
) -> int:
    """Run the command line; returns the exit code (see the module docstring)."""
    out, err = out or sys.stdout, err or sys.stderr
    args = build_parser().parse_args(argv)
    if backend is None:
        from ...library import SIMULATOR_ENV, SimulatorSetting, default_backend

        environ = dict(os.environ)
        if args.simulator and environ.get(SIMULATOR_ENV, "").strip().lower() != "multi":
            environ[SIMULATOR_ENV] = "1"  # simulated, whatever was exported
        try:
            backend = default_backend(environ)
        except SimulatorSetting as e:
            return _error(err, str(e), EXIT_USAGE)
    try:
        return args.run(HidGateway(backend), args, out)
    except NoDongle as e:
        return _error(err, f"{e}", EXIT_NO_DEVICE)
    except MouseAsleep as e:
        return _error(err, f"the mouse does not answer ({e}): move it and try again", EXIT_ASLEEP)
    except (NotSupported, MouseChanged) as e:
        return _error(err, f"not supported: {e}", EXIT_NOT_SUPPORTED)
    except InvalidValue as e:
        return _error(err, f"invalid value: {e}", EXIT_INVALID)
    except VerifyFailed as e:
        return _error(err, f"{e} (read back another value)", EXIT_VERIFY)
    except PulsarError as e:  # pragma: no cover - every PulsarError is one of the above
        return _error(err, str(e), EXIT_ERROR)


def run() -> None:
    """Console entry point."""
    sys.exit(main())

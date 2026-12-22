# Pulsar Mouse Plugin for MiraBox Stream Dock

[![CI](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/actions/workflows/ci.yml/badge.svg)](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/actions/workflows/ci.yml)
[![Coverage](https://raw.githubusercontent.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/python-coverage-comment-action-data/badge.svg)](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/tree/python-coverage-comment-action-data)
[![Release](https://img.shields.io/github/v/release/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin)](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/total)](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/releases)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux%20(CLI)-informational)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A [MiraBox Stream Dock](https://www.mirabox.com/) plugin that shows the **battery and settings of a Pulsar
mouse** on a knob or a key, and **changes them from the Stream Dock**: DPI step, polling rate, lift-off
distance, profile, debounce, sleep timer, motion sync, angle snapping and ripple control.
It talks to the mouse's USB dongle (or its cable) directly: Pulsar Fusion does not need to be running or
installed. Several mice and dongles can be connected at once; each key or knob can follow its own.

![The knob on a Stream Dock N4 Pro E](docs/images/device-control-bar.png)

*On the device: the N4 Pro E control bar, next to Stream Dock's own knobs.*

## Features

- **Knob** (control bar): the mouse model, the battery (gauge, percent, a bolt while charging) and one
  setting in large type with one dot per possible value. Choose the setting: DPI step (default), polling
  rate, lift-off distance, profile, debounce time, sleep timer or low-power threshold. Turn to go to the
  next / previous value, press to read the mouse again.
- **Key**: the same on a key face. On press: next or previous DPI step (wrapping around like the mouse's own
  DPI button), next polling rate, next lift-off distance, next profile, motion sync / angle snapping /
  ripple control on or off, or just read again. The key shows the value it changes.
- **Several devices**: every dongle (1K and 8K) and every mouse on its cable is found. Each action follows
  "the first device found" or one device you pick in its settings. A mouse charging on its cable while its
  dongle is plugged in is shown as one device.
- Only the values the mouse and its connection take are offered (8000 Hz only behind an 8K dongle, 0.7 mm
  only on the wireless models, no sleep timer on a wired-only mouse), and every change is read back.
- White-only pictures that match Stream Dock's built-in knobs (Mic, Brightness).
- The label shows the mouse model (for example `X2H V3`) or simply `Mouse`.
- Reads every 30 seconds while a knob or key is on screen, so a change made on the mouse (its DPI button)
  shows up too. While the mouse sleeps, the last reading stays on screen.
- No vendor software, no network, no account.

### Knob

![Knob states: the DPI in several states, then the other settings](docs/images/knob-states.png)

### Key

![Key states: the DPI in several states, then the other presses](docs/images/key-states.png)

## Requirements

| | |
|---|---|
| Stream Dock | MiraBox Stream Dock software on Windows 10 / 11 (tested with 3.10.206 on Windows 11) or macOS 11+ (Apple silicon build, not yet tested on a Mac). The knob needs a device with knobs and a control bar (tested on the **N4 Pro E**, firmware V4.N4 Pro E_HXWY.02.015); the key works on any device with keys. |
| Connection | Pulsar **1K dongle** (USB `3710:5402`), **8K dongles** (`3710:5403` with the status LED, `3710:5404`), or the mouse's own USB cable. |
| Mouse | Mice driven by Pulsar Fusion 1.0.5.4, see below. |

| Mouse | Reading | Changing settings |
|---|---|---|
| Pulsar X2H V3 | tested | DPI step, polling rate, debounce time and low-power threshold tested; the other settings expected (same protocol) |
| Pulsar Xlite v4, X2 V3, X2A V3, X3, X3 LHD, Feinmann F01 | expected (same protocol) | expected (same protocol) |
| Pulsar Xlite V3 Wired, X2 V2 Wired, X2H Wired, X2A Wired (cable only) | expected (same protocol) | expected (same protocol) |
| Other Pulsar mice (CrazyLight, eS, signature and collab models, the wireless X2 V2 and older) | not supported | never written |

Other mice speak another protocol. The plugin only opens the dongles and cables of the models in the table,
and only writes to those models. On any other mouse it shows what it can read and never writes anything.
Reports for untested models and connections are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

### Settings per model and connection

| Setting | Values | Where |
|---|---|---|
| DPI step | the steps of the active profile (1-6) | all |
| Polling rate | 125, 250, 500, 1000 Hz | all |
| | 2000, 4000, 8000 Hz too | behind an 8K dongle |
| Lift-off distance | 0.7, 1, 2 mm | wireless models (Xlite v4, X2 V3, X2H V3, X2A V3, X3, X3 LHD, Feinmann F01) |
| | 1, 2 mm | wired models (14xx) |
| Profile | 1 to the number of profiles the mouse reports | all |
| Debounce time | 0-15 ms (offered: 0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15) | all; 0-20 ms on the Xlite v4 |
| Sleep timer | 30 s, 1, 2, 3, 5, 10, 15 min | mice with a battery |
| Low-power threshold | 5, 10, 15, 20, 25, 30 % | mice with a battery |
| Motion sync, angle snapping, ripple control | on / off | all |

The library (`src/pulsar_mouse/`) and the [command line](#command-line) also read and write the DPI values, the
LED effect, brightness and colour and the 8K dongle's status LED (see [docs/protocol.md](docs/protocol.md));
the Stream Dock actions do not use them yet.

## Install

Every [release](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/releases/latest) has:

| File | For |
|---|---|
| `com.unotakashi.pulsarmouse.sdPlugin.zip` | the Stream Dock plugin, for Windows and macOS (one zip for both) |
| `pulsar-mouse-<version>-windows-x86_64.zip` | the [command line](#command-line) on Windows |
| `pulsar-mouse-<version>-macos-arm64.tar.gz` | the command line on macOS (Apple silicon) |
| `pulsar-mouse-<version>-linux-x86_64.tar.gz` | the command line on Linux, with the udev rule |
| `*.src.rpm` | the exact sources of the libraries the Linux command line bundles from the hidapi wheel (AlmaLinux 8 source packages; libusb, libudev, libblkid and libmount are under the LGPL) |
| `SHA256SUMS.txt` | checksums of the files above |

The builds are made by [GitHub Actions](.github/workflows/build.yml) from the tagged commit, with build provenance
attestations (`gh attestation verify <file> --repo Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin`). v0.1.0 was built
before the repository was renamed from `Mirabox-Pulsar-Mouse-Controller-Plugin`: verify its files with
`--repo Uno-Takashi/Mirabox-Pulsar-Mouse-Controller-Plugin` (or `--owner Uno-Takashi`).
The Windows plugin is tested on a real device; the macOS and Linux builds are smoke-tested by CI with the simulated
mouse but not yet with real hardware. Reports are welcome.

### The Stream Dock plugin

1. Download `com.unotakashi.pulsarmouse.sdPlugin.zip`.
2. Quit Stream Dock (Windows: right-click the tray icon, then Exit; macOS: quit it from the menu bar).
3. Unzip it into Stream Dock's plugins folder, so that you get a `com.unotakashi.pulsarmouse.sdPlugin` folder there:
   - Windows: `%APPDATA%\HotSpot\StreamDock\plugins\`
   - macOS: `~/Library/Application Support/HotSpot/StreamDock/plugins/`
4. Start Stream Dock. The actions are in the **Pulsar Mouse** category.

To update, quit Stream Dock and replace the folder (the running plugin cannot be overwritten). To uninstall, quit
Stream Dock and delete the folder.

The binaries are not code-signed. Windows SmartScreen or an antivirus may warn about `PulsarMouse.exe`; on macOS,
if Gatekeeper blocks the plugin, remove the quarantine flag once:
`xattr -dr com.apple.quarantine ~/Library/Application\ Support/HotSpot/StreamDock/plugins/com.unotakashi.pulsarmouse.sdPlugin`.

### The command line

Unpack the archive for your system and put `pulsar-mouse` on your `PATH`. On Linux, install the udev rule from the
archive once (see its `README.txt`) to use the dongle without root.

## Usage

Drag an action from the **Pulsar Mouse** category onto the Stream Dock:

| Action | Where | Settings |
|---|---|---|
| Mouse Settings & Battery (knob) | a knob | Device: first device found / one of the connected devices. Knob: DPI step / polling rate / lift-off distance / profile / debounce time / sleep timer / low-power threshold. Label: mouse model / "Mouse" |
| Mouse Settings & Battery (key) | a key | Device: as above. On press: next DPI step / previous DPI step / read again only / next polling rate / next lift-off distance / next profile / motion sync on-off / angle snapping on-off / ripple control on-off. Label: mouse model / "Mouse" |

The Device list shows every connected dongle and cabled mouse, for example `X2H V3 (1K dongle)` or
`Xlite v4 (8K dongle)`; press ↻ to look again. A device that is not connected right now keeps its
place as "Saved device (not connected)". With "First device found", dongles come before cables.

| On screen | Meaning |
|---|---|
| `--` battery and `----` value | No reading yet: nothing is plugged in, the chosen device is not connected, or the mouse has not answered since the plugin started. |
| `N/A` | This mouse has no such setting (a sleep timer on a wired-only mouse). |
| The values do not change | The mouse is asleep: move it, then press the knob (or a "read again" key). |
| ⚠ after turning or pressing | The mouse did not take the value (asleep, or it read back another value), or the mouse is not one the plugin writes to. |

The knob stops at the first and the last value. The key wraps around.

## How it works

The dongle (or the mouse on its cable) answers 64-byte HID feature reports on its USB interface 3, the same
requests Pulsar Fusion 1.0.5.4 sends. The plugin reads the battery, the profile, the DPI table and the
sensor, timing and lighting settings, and writes only the registers in a documented allowlist, each value
checked against the model and the connection first and read back after. It never resets the mouse, never
changes button bindings and never writes macros. The details are in [docs/protocol.md](docs/protocol.md).

Run Pulsar Fusion and this plugin at the same time only if you need to: both ask the dongle through
the same reply register and may now and then miss an answer (the plugin then shows the last reading).

## Command line

`pulsar-mouse` reads and changes the same settings from a terminal, on Windows, macOS and Linux (Stream Dock
is not needed). Download the file for your system from the
[latest release](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/releases/latest), or run
it from a checkout with `uv run python cli.py`.

```console
$ pulsar-mouse list
5402-3403-pf7866c94c9  X2H V3 (1K dongle)
$ pulsar-mouse status
X2H V3 (1K dongle)  5402-3403-pf7866c94c9
  battery      14 %
  profile      1 of 6
  DPI          400 DPI (step 1 of 3: 400, 800, 1600)
  polling      1000 Hz
  lift-off     1 mm
  ...
$ pulsar-mouse set polling 500
polling: 500 Hz
$ pulsar-mouse set lod 0.7 --device 5402-3403-pf7866c94c9
lod: 0.7 mm
```

| Command | What it does |
|---|---|
| `pulsar-mouse list [--json]` | the connected dongles and cabled mice (id, name, connection) |
| `pulsar-mouse status [--device ID] [--profile N] [--json]` | battery, charging, profile, DPI steps, polling rate, lift-off, motion sync, angle snapping, ripple, debounce, sleep timer, low-power threshold, LED, the 8K dongle's LED |
| `pulsar-mouse set [--device ID] <setting> <value>` | one setting, checked against the mouse and its connection, written and read back |
| `pulsar-mouse --simulator ...` | the same on a simulated mouse (also `PULSAR_MOUSE_SIMULATOR=1`, or `=multi` for several; `0`, `false`, `no` or `off` mean the real devices, any other value is refused) |
| `pulsar-mouse --version` | the version |

Settings for `set`: `dpi-step`, `profile`, `dpi` (`--step N`), `dpi-steps 400,800,1600` (`--active N`),
`polling` (Hz), `lod` (mm), `motion-sync` / `angle-snap` / `ripple` (`on` / `off`), `debounce` (ms), `sleep`
(seconds, or `5min`), `low-power` (%), `led-effect off|steady|breathing` (`--speed N`), `led-brightness`
(0-255), `led-color RRGGBB`, `dongle-led connection|battery`. Per-profile settings take `--profile N`.
`pulsar-mouse set --help` lists them with their ranges.

Exit codes: `0` done, `2` usage, `3` no device (or not the one asked for), `4` the mouse sleeps or does not
answer, `5` not supported by this mouse or connection, `6` invalid value, `7` the mouse read back another value.

**Linux**: a normal user may not open USB HID devices. Install the udev rule once, then replug the dongle:

```bash
sudo cp packaging/linux/70-pulsar-mouse.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

### As a Python library

`src/pulsar_mouse/` works on its own (it needs only `hidapi`; put `src` on the Python path):

```python
from pulsar_mouse import discover, open_device

for info in discover():  # every dongle and cabled mouse
    print(info.id, info.name)  # 5402-3403-pf7866c94c9 X2H V3 (1K dongle)
mouse = open_device()  # the first one, or open_device(info.id)
settings = mouse.read_settings()
print(settings.battery, settings.dpi, settings.polling_hz, settings.lift_off_mm)
mouse.set_polling_rate(500)  # returns the settings read back; raises on a refused value
```

## Troubleshooting

- The plugin writes a log to `%APPDATA%\HotSpot\StreamDock\plugins\com.unotakashi.pulsarmouse.sdPlugin\logs\plugin.log`.
- "no Pulsar dongle ... or cabled Pulsar mouse found": nothing of the table above is plugged in.
- "device ... is not connected": the device chosen in the action's settings is not plugged in. Choose
  another one, or "First device found".
- "unknown mouse 0x....: not writing": the paired mouse is not in the table above. Please open an issue
  with that number.
- "no mouse paired": the dongle has no mouse; pair it with Pulsar Fusion.

## Development

The code is organised in layers (Clean Architecture): a pure `domain` (models, encodings, write rules), an
`application` layer (use cases and ports, the shared monitor), `adapters` (HID, simulator, pictures, Stream
Dock, command line) and composition roots that wire them; a test enforces the dependency rule. Tests are
organised the same way and run without hardware, with branch coverage (at least 90 %).

See [docs/development.md](docs/development.md): set-up with [uv](https://docs.astral.sh/uv/), the layer map,
tests, the built-in mouse simulator (`PULSAR_MOUSE_SIMULATOR=1`, or `=multi` for several devices), building
the plugin and the command line, and releasing.
Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). AI coding agents: read [AGENTS.md](AGENTS.md).

## Credits

- The dongle protocol follows the reverse engineering in
  [AnyByte/XliteMouseControl](https://github.com/AnyByte/XliteMouseControl) (MIT).
- The plugin runtime is derived from the Python SDK of
  [MiraboxSpace/StreamDock-Plugin-SDK](https://github.com/MiraboxSpace/StreamDock-Plugin-SDK) (MIT).

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

[MIT](LICENSE). This project is not affiliated with or endorsed by Pulsar Gaming Gears or MiraBox.
Pulsar and Stream Dock are trademarks of their respective owners.

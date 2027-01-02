# Development

## Set-up

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14 (always uv's own build, the version in
`.python-version`; `python-preference` in `pyproject.toml` keeps a system Python out of the binaries).

```bash
uv sync                 # create .venv with the runtime and dev dependencies
uv run pytest -q        # all tests with branch coverage (fails under 90 %), incl. end-to-end runs
uv run ruff check .     # lint
uv run ruff format .    # format
```

The tests need no hardware. Everything that talks to a dongle or a cabled mouse can use the simulator
(`src/pulsar_mouse/adapters/simulator/`): `SimulatedMouse` (per model: lift-off encoding, battery or not; per
profile: DPI table, lift-off, LED), `SimulatedDongle` (5402, 5403 with the status LED, 5404), `SimulatedCable`,
and `SimulatedBus`, which holds several of them behind hidapi's `enumerate()` / `open()`. Any request the
protocol does not define, and any value a model would not take, raises `OSError`, so a test fails if the
library ever sends one.

### Dev Container

`.devcontainer/` sets up the same environment in a container (uv, Python, gh, Claude Code, rtk), with the host's
`~/.claude` and `~/.config/gh` mounted. USB devices are not passed into the container, so it sets
`PULSAR_MOUSE_SIMULATOR=1`: the plugin, the command line and the tests use the simulated dongle there. Use a host
terminal to talk to a real mouse.

### Maintenance

`.claude/skills/maintenance/SKILL.md` is the runbook for periodic maintenance (security fixes first, then the Dev
Container, the pinned GitHub Actions, Python and the dependencies, the upstream protocol and SDK sources, and an
optional patch release). Claude Code runs it as `/maintenance`; it also works as a checklist by hand.

### Releasing with Claude Code

`.claude/skills/release/SKILL.md` is the runbook for publishing a version (see [Releasing](#releasing)): choosing
the version, the version bump pull request, the tag, and checking the published files, checksums and build
provenance. Claude Code runs it as `/release` and asks before anything public happens.

## Layers and the dependency rule

The code is split into layers (Clean Architecture). Each layer imports only the layers inside it:

```
             composition roots: pulsar_mouse/__init__.py + library.py (library), main.py (plugin), adapters/cli
                                      |
adapters:  hid   simulator   render   streamdock   cli      (devices, pictures, Stream Dock, terminal)
                                      |
application:   use_cases   ports   mouse   monitor          (what the program does, through ports)
                                      |
domain:   models  link  codecs  settings  devices  gate  writes  choices  errors   (pure rules, no I/O)
```

- **domain** is pure Python: no I/O, threads or clocks, no hid, PIL or websocket. It knows the models,
  dongles and polling rates, how values are encoded in the registers, which writes are allowed (`gate`), how
  a change is planned and verified (`writes`), how devices are identified and found again (`devices`).
- **application** holds the use cases (list, find, read, change a setting: check, read, plan, write, read back,
  verify) and the shared monitor (one poller per device setting, serialised writes). It reaches the outside
  only through the ports in `application/ports.py` (`MouseGateway` / `MouseSession`, `Scheduler`, `TaskRunner`,
  `Log`, all `typing.Protocol`).
- **adapters** implement the ports and talk to the world: `hid` (the 64-byte wire protocol over hidapi),
  `simulator` (fake hardware with hidapi's shape), `render` (Pillow pictures from a plain `Picture` view
  model), `streamdock` (the plugin runtime, the knob / key controllers and their presenter), `cli`.
- **composition roots** wire concrete adapters into the use cases: the library facade (`pulsar_mouse`,
  `library.py`), the plugin (`pulsar_mouse/main.py`) and the command line (`adapters/cli/app.py`). The root
  `main.py` and `cli.py` only put `src` on the path; they are the PyInstaller entry points.

`tests/test_architecture.py` reads every module's imports and fails when a layer imports an outer one, when
the domain or the application imports hid, PIL or websocket, when `render` imports domain objects, or when
`hid` / `simulator` import the Stream Dock or render adapters.

## Layout

```
.
├── main.py, main.spec                    the plugin's entry point and PyInstaller build (PulsarMouse.exe)
├── cli.py, cli.spec                      the command line's entry point and PyInstaller build (pulsar-mouse)
├── src/pulsar_mouse/
│   ├── __init__.py, library.py           the library facade: discover(), open_device(), the backend choice
│   ├── main.py                           the plugin's composition root
│   ├── domain/                           models, link, codecs, settings, devices, gate, writes, choices, errors
│   ├── application/                      ports, use_cases, mouse, monitor
│   └── adapters/
│       ├── hid/                          transport (frames, one request at a time), registers, gateway
│       ├── simulator/                    simulated mice, dongles, cables, bus, scenarios
│       ├── render/                       the white-only pictures
│       ├── streamdock/                   runtime/ (SDK-derived), actions/ (knob, key), presenter
│       └── cli/                          the pulsar-mouse command line
├── com.unotakashi.pulsarmouse.sdPlugin/  what goes into Stream Dock's plugins folder (manifest, property inspector, images)
├── packaging/linux/                      the udev rule for Linux
├── scripts/
│   ├── make_images.py                    draws the plugin's icons and default pictures
│   ├── screenshots.py                    draws docs/images
│   ├── exe_smoke.py                      runs the end-to-end test against the built plugin exe
│   ├── cli_smoke.py                      runs the built command line against the simulator
│   └── package.py                        builds the release files (plugin zip, command line archives)
├── tests/
│   ├── domain/                           pure unit tests
│   ├── application/                      use cases and the monitor with in-memory fake ports (fakes.py)
│   ├── adapters/                         hid, simulator, render, streamdock, cli (on the simulator)
│   ├── e2e/                              the plugin process against a fake Stream Dock
│   ├── test_architecture.py              the dependency rule
│   └── test_composition.py, test_versions.py
└── docs/
```

## Running with a simulated mouse

Set `PULSAR_MOUSE_SIMULATOR=1` and the plugin (and the library, and the command line) talks to the simulator
(one 1K dongle with an X2H V3) instead of USB; `PULSAR_MOUSE_SIMULATOR=multi` simulates a desk with several
devices (an X2H V3 on a 1K dongle, an Xlite v4 on an 8K dongle with the status LED, an X2 V3 on its cable
with its dongle plugged in too, and an Xlite V3 Wired). Only these two values turn the simulator on; unset, `0`, `false`, `no` and `off` mean the real devices, and any
other value (a typo such as `mutli`) is refused: the command line exits with 2 and the plugin logs it and does
not start. The command line's `--simulator` always simulates. This works on any OS, also inside Stream Dock, which
is handy to try the pictures, the device list and the controls without a mouse. The end-to-end test
(`tests/e2e/test_e2e.py`) starts `main.py` that way against a fake Stream Dock.

## Using the library

`src` must be on the path (`uv run` does it for the tests through `pyproject.toml`; elsewhere add it).

```python
from pulsar_mouse import discover, open_device
from pulsar_mouse.adapters.simulator import multi_bus

bus = multi_bus()  # leave it out to use the real devices (hidapi)
for info in discover(bus):
    print(info.id, info.name, info.link.connection)
mouse = open_device(discover(bus)[1].id, bus)
s = mouse.read_settings()  # Settings: battery, steps, polling_hz, lift_off_mm, led_*, ...
mouse.set_polling_rate(8000)  # an 8K dongle; InvalidValue on a 1K dongle or a cable
mouse.apply("lod", 0.7)  # by name, as the plugin's monitor does
```

Every setter validates the value against the model and the connection (`InvalidValue`, `NotSupported`),
skips the write when the mouse already has the value, writes, reads everything back and raises
`VerifyFailed` if the value did not stick.

## The command line

`cli.py` runs `pulsar-mouse` from the source tree:

```bash
uv run python cli.py --simulator list
uv run python cli.py --simulator status --json
uv run python cli.py --simulator set polling 500
PULSAR_MOUSE_SIMULATOR=multi uv run python cli.py list
```

Its tests (`tests/adapters/cli/`) run it in-process and as a subprocess with `--simulator`.

## Talking to the real dongle

WSL cannot see USB HID devices. To probe the dongle from WSL, run the Windows Python through the Windows uv:

```bash
uv.exe run --no-project --python 3.14 --with hidapi python -c "import hid; print(hid.enumerate(0x3710, 0))"
```

To try the library itself there, copy `src/pulsar_mouse/` into a folder on the Windows side and call
`pulsar_mouse.discover()` and `pulsar_mouse.open_device().read_settings()` (nothing but reads). To be sure
nothing else is sent, wrap the device that `HidapiBackend.open` (in `adapters/hid/gateway.py`) returns and
refuse any frame whose register byte (index 3 of the 65 bytes) lacks the read bit `0x80`.

On Linux, install `packaging/linux/70-pulsar-mouse.rules` (see the README) so that a normal user may open the
devices; the hidapi wheel's `hid` module uses libusb there.

Read requests are safe. Do not send anything but the frames in [protocol.md](protocol.md), and try writes
only on a mouse whose owner is there to put its settings back.

## Building

PyInstaller cannot cross-compile: build each executable on the system it is for (or let CI do it).

The plugin (Windows and macOS; `CodePathWin` / `CodePathMac` in the manifest name the two binaries):

```bash
uv sync --frozen
uv run --frozen pyinstaller --noconfirm main.spec      # dist/PulsarMouse.exe on Windows, dist/PulsarMouse on macOS
uv run --frozen python scripts/exe_smoke.py              # the end-to-end test against the binary
uv run --frozen python scripts/licenses.py --platform windows-x86_64 --build build/main --build build/cli \
    --out dist/THIRD_PARTY_LICENSES-windows-x86_64.txt   # the full licence texts of what the binaries bundle
uv run --frozen python scripts/package.py plugin --win dist/PulsarMouse.exe \
    --licenses dist/THIRD_PARTY_LICENSES-windows-x86_64.txt   # and/or --mac dist/PulsarMouse, with its licences
```

`scripts/licenses.py` reads what PyInstaller bundled from its tables of contents (`build/*/PYZ-00.toc`,
`PKG-00.toc`) and writes the name, exact version and full licence text of each part; it fails when anything bundled
has no licence text. Run it with the interpreter that built the binaries. `packaging/licenses/` holds the upstream
texts the build environment does not ship (the libraries linked into Python, the Linux libraries the hidapi wheel
vendors, libgcc).

The release zip carries both binaries (`--require-all`); `.github/workflows/build.yml` builds each on its own
runner and assembles the zip. To try a build in Stream Dock: quit Stream Dock, unzip into its plugins folder
(Windows `%APPDATA%\HotSpot\StreamDock\plugins\`, macOS `~/Library/Application Support/HotSpot/StreamDock/plugins/`),
start Stream Dock. New actions and manifest changes are only read at start-up. The plugin code itself has no
Windows-only calls (logs go to `logs/` next to the executable on every system).

The command line (Windows, macOS, Linux):

```bash
uv sync --frozen
uv run --frozen pyinstaller --noconfirm cli.spec        # dist/pulsar-mouse (dist\pulsar-mouse.exe on Windows)
uv run --frozen python scripts/cli_smoke.py            # the built binary against the simulator
uv run --frozen python scripts/licenses.py --platform linux-x86_64 --build build/cli --out dist/THIRD_PARTY_LICENSES-linux-x86_64.txt \
    --sources dist/SOURCES-linux-x86_64.json   # the exact source packages a release attaches (scripts/sources.py)
uv run --frozen python scripts/package.py cli --binary dist/pulsar-mouse --platform linux-x86_64 \
    --licenses dist/THIRD_PARTY_LICENSES-linux-x86_64.txt
```

The hidapi wheel carries its native code on all three systems (on Linux also libusb and libudev, which
PyInstaller collects); `hid` is imported lazily, so the spec lists it as a hidden import.

## Images

`scripts/make_images.py` draws everything in `com.unotakashi.pulsarmouse.sdPlugin/static/img` and
`scripts/screenshots.py` draws `docs/images` (except `device-control-bar.png`, a photo of a real device).
Run both after changing `src/pulsar_mouse/adapters/render/` and commit the results.

## Releasing

1. Update the version in `pyproject.toml`, `com.unotakashi.pulsarmouse.sdPlugin/manifest.json` **and**
   `src/pulsar_mouse/_version.py` (and `uv lock`; `tests/test_versions.py` checks they agree), and add a
   section to `CHANGELOG.md` (`## [x.y.z] - YYYY-MM-DD`).
2. Commit, then tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`.
3. The release workflow (`release.yml`) runs the same lint, tests and image check as CI on the tagged commit
   (`test.yml`), and (`build.yml`) builds and tests the plugin binaries on Windows and macOS and the command line on Windows, macOS and Linux, checks that the tag matches the versions,
   assembles the plugin zip, and publishes a GitHub release with the files, `SHA256SUMS.txt` and build provenance
   attestations, using the CHANGELOG section as the notes.
4. Check the release: the five files are there, `sha256sum -c SHA256SUMS.txt` passes on a download, and
   `gh attestation verify <file> --repo Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin` succeeds (v0.1.0 predates the
   rename and verifies with `--repo Uno-Takashi/Mirabox-Pulsar-Mouse-Controller-Plugin`).

The full checklist, with how to choose the version and what to do when a release goes wrong, is the release
skill (`.claude/skills/release/SKILL.md`).

**Sources attached to every release.** The Linux command line bundles libraries the hidapi wheel vendors
(AlmaLinux 8 builds; libusb, libudev, libblkid and libmount are under the LGPL). `scripts/licenses.py --sources`
lists their exact source packages from the libraries' own debug links, and the package job of `build.yml` runs
`scripts/sources.py`, which downloads each `.src.rpm` from vault.almalinux.org and verifies it: the repository's
`repomd.xml` signature against AlmaLinux 8's key (pinned fingerprint), the primary metadata's checksum, the
package's sha256, and the RPM header's name, version and release against the list. The packages go into the release
files and `SHA256SUMS.txt`; a missing or mismatched one fails the build, so nothing is published without them, and
the release job checks every file against `SHA256SUMS.txt` before publishing. libgcc_s (GPL-3.0 with the GCC
Runtime Library Exception) has no source package attached: the exception allows distributing the run-time library
with the program without the GPL's obligations. To try the download: `uv run --no-project python
scripts/sources.py --list dist/SOURCES-linux-x86_64.json --out /tmp/sources` after the Linux licence step.


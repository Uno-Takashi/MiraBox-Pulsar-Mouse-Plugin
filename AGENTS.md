# AGENTS.md

Guidance for AI coding agents (Claude Code, Codex, Copilot and others) working on this repository.
Humans: see [README.md](README.md) and [docs/development.md](docs/development.md).

## What this is

A MiraBox Stream Dock plugin written in Python and packaged with PyInstaller as `PulsarMouse.exe`, plus a
command line (`pulsar-mouse`) and a Python library (`pulsar_mouse`) for Pulsar mice of the Pulsar Fusion
1.0.5.4 protocol. It reads the mice through their USB dongles or cables (HID feature reports), shows the
battery and one setting (DPI step, polling rate, lift-off distance, profile, ...) on a knob (the N4 Pro
control bar, 176x112) or a key (144x144), and changes it. Several devices can be connected at once.

## Commands

```bash
uv sync                          # set up
uv run pytest -q                 # tests with branch coverage (fails under 90 %); no hardware needed
uv run ruff check . && uv run ruff format --check .
uv run python cli.py --simulator status     # the command line on a simulated mouse
uv run python scripts/make_images.py        # after changing adapters/render or the icons
uv run python scripts/screenshots.py        # regenerate docs/images
```

Building: `uv run pyinstaller --noconfirm main.spec` (the plugin, on Windows or macOS; then `scripts/exe_smoke.py`
and `scripts/package.py plugin`) and `uv run pyinstaller --noconfirm cli.spec` (the command line, on Windows, macOS
or Linux; then `scripts/cli_smoke.py` and `scripts/package.py cli`); before packaging, `scripts/licenses.py` writes
the full licence texts of what the binaries bundle (every archive carries them). CI runs the checks (`.github/workflows/test.yml`)
and builds all of them (`build.yml`) on every push; a `v*` tag runs both again and then publishes a release
(`release.yml`).

Environment: `.devcontainer/` (simulated mouse, no USB in the container). Periodic maintenance:
`.claude/skills/maintenance/SKILL.md` (`/maintenance`). Publishing a version: `.claude/skills/release/SKILL.md`
(`/release`).

## Layers (Clean Architecture)

`src/pulsar_mouse/`, with the dependency rule enforced by `tests/test_architecture.py`:

```
domain  <-  application  <-  adapters  <-  composition roots
```

- `domain/` - pure Python, no I/O, no threads, no hid / PIL / websocket. `models` (model, dongle, polling
  tables), `link` (`Link`: one connection and what may be done over it), `codecs` (lift-off, polling codes,
  DPI table bytes), `settings` (`Settings`, `Battery`), `devices` (`DeviceInfo`, stable ids, `resolve`, the
  cable / dongle merge), `gate` (the write rules every frame passes), `writes` (planning a change: validate,
  the writes, how to verify), `choices` (the values a control steps through), `errors`.
- `application/` - use cases and ports; imports only the domain (and `threading`). `ports` (`MouseGateway`,
  `MouseSession`, `Scheduler`, `TaskRunner`, `Log` as `typing.Protocol`), `use_cases` (list, find, read,
  change a setting: check, read, plan, write, read back with busy retries, verify), `mouse` (`Mouse`, the
  library object with every setter), `monitor` (`MouseMonitor` / `MonitorRegistry` / `View`: one poller per
  device setting, serialised writes, readings shared between monitors of the same device).
- `adapters/`:
  - `hid/` - `transport` (64-byte frames, one request at a time under the process-wide `lock`, resend, 30 ms
    write gap, asks the gate), `registers` (which request answers what), `gateway` (`HidGateway`,
    `HidSession`, `HidapiBackend`: discovery and sessions implementing the ports).
  - `simulator/` - simulated mice, dongles, cables and a bus with hidapi's `enumerate()` / `open()` shape.
  - `render/` - the white-only pictures from a plain `Picture` view model (imports no domain or application).
  - `streamdock/` - `runtime/` (WebSocket, dispatch, `Action`, `Timer`, `Logger`; derived from the MiraboxSpace
    SDK), `actions/` (the knob and key controllers; `action_factory(registry)`), `presenter` (View -> Picture).
  - `cli/` - `pulsar-mouse` (`list`, `status`, `set`), a second composition root.
- Composition roots: `pulsar_mouse/__init__.py` + `library.py` (the library facade: `discover`, `open_device`,
  backend choice incl. `PULSAR_MOUSE_SIMULATOR`), `main.py` (the plugin), `adapters/cli/app.py`. The root
  `main.py` and `cli.py` only put `src` on the path (PyInstaller entry points).
- `com.unotakashi.pulsarmouse.sdPlugin/`: manifest, property inspector (`pi.js` binds `data-setting` selects
  to the action's settings and fills the device list from `listDevices`), images.
- `docs/protocol.md`: every register, its encoding, the per-model rules and the sources.

## Rules

- **Dependency rule.** Inner layers never import outer ones. New domain code is pure; new I/O goes into an
  adapter behind a port. Wire concrete adapters only in a composition root. `tests/test_architecture.py`
  must pass.
- **Hardware safety.** Only the registers in `domain.gate.ALLOWED_WRITES` (documented in
  `docs/protocol.md`, "Registers written") are ever written, only through `Transport.transact` (which asks
  the gate), and only to the models in `domain.models.MODELS`. Never write the factory reset (`01/0C`), the
  profile reset (`02/05`), macros (category `06`) or button bindings (`04/01`); do not add other writes,
  send frames of other shapes, open other PIDs or interfaces, or widen the model list without a source and
  a tested report. Reads are fine. A new register needs its source in `docs/protocol.md`, a plan in
  `domain/writes.py`, simulator support and tests. Do not try writes on real hardware without the user present.
- **Language.** Code, comments, docstrings, docs, commit messages and UI strings are in English.
- **Style.** Python 3.12, ruff (line length 120). Keep modules small and typed. Prefer explicit code over
  dynamic discovery (actions are registered in `adapters/streamdock/actions/__init__.py`, so PyInstaller
  sees them).
- **Tests.** Organised by layer (`tests/domain`, `tests/application` with the in-memory fakes in
  `tests/application/fakes.py`, `tests/adapters/*` on the simulator, `tests/e2e`). Every behaviour change
  comes with tests that run without hardware. `uv run pytest -q` (coverage at least 90 %, branch) and ruff
  must pass.
- **Pictures.** Change drawing only in `adapters/render`; regenerate `static/img` and `docs/images` with the
  scripts and commit the PNGs. Keep the white-only look that matches Stream Dock's built-in knobs.
- **Versions.** `pyproject.toml`, `manifest.json` and `src/pulsar_mouse/_version.py` carry the same version
  (`tests/test_versions.py`); the release workflow checks it against the tag. Add a `CHANGELOG.md` entry for
  user-visible changes.
- **Threads.** HID access happens off the WebSocket thread (monitor jobs, `MonitorRegistry.list_devices`);
  the lock in `adapters/hid/transport.py` keeps one request at a time for the whole process. Do not call the
  dongle from event handlers directly.

## Gotchas

- WSL cannot see USB devices; to try the real dongle use the Windows Python (see docs/development.md).
- Stream Dock must be quit before replacing `PulsarMouse.exe`, and only reads the manifest at start-up.
- The packaged plugin has no console (`console=False`); logs go to `logs/plugin.log` next to the executable.
- `setImage` has no state field, so the actions resend the whole picture when anything changes.
- The mouse sleeps after a short idle time: reads then fail with `MouseAsleep` (the dongle still answers
  `01/84`, so discovery works); keep the last reading.
- A mouse on its cable turns its radio off: its dongle answers "no radio link". Discovery merges the two.
- Pulsar's dongles have no USB serial number: device ids come from the HID path (stable per USB port).
- On Linux the hidapi wheel's `hid` module uses libusb; users need `packaging/linux/70-pulsar-mouse.rules`.

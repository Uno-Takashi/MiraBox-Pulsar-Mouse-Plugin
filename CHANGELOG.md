# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- The release binaries are built with Python 3.14 (3.14.11; before, 3.12.16), and `THIRD_PARTY_LICENSES.txt` has the
  licences of the libraries it adds (Zstandard, mimalloc, and zlib-ng on Windows). Running from a checkout and using
  the Python library need Python 3.14.

## [0.1.1] - 2026-12-22

### Changed

- The project is now called Pulsar Mouse Plugin (the name Stream Dock shows in its plugin list), and the
  repository moved to [Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin](https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin)
  (old links redirect). The plugin and action UUIDs are unchanged, so placed knobs and keys keep their settings.
- `pulsar-mouse list --json` exits with 3 when no device is found, like `pulsar-mouse list`.
- `PULSAR_MOUSE_SIMULATOR` turns the simulator on only for `1` or `multi`; unset, `0`, `false`, `no` and `off` mean
  the real devices, and any other value is refused (the command line exits with 2, the plugin does not start)
  instead of silently using the real mouse. `--simulator` always simulates.
- The plugin zip now carries `LICENSE` and `THIRD_PARTY_NOTICES.md`, and the notices list the libraries the
  binaries bundle (Python, Pillow and its libraries, websocket-client, hidapi, OpenSSL, and libusb / libudev on
  Linux) with their licences.
- Every plugin zip and command line archive also carries `THIRD_PARTY_LICENSES.txt`: the full licence and copyright
  texts of everything the binaries bundle, with the exact versions and where their sources are (for the Linux
  libraries the hidapi wheel vendors, the exact AlmaLinux 8 source package). It is written at build time from what
  PyInstaller bundled. The Windows binaries leave out the Universal C run-time, which Windows 10 and later ship.
- Every release also attaches those exact source packages (`*.src.rpm`; libusb, libudev, libblkid and libmount are
  under the LGPL), downloaded and verified against AlmaLinux's signed repository metadata when the release is built.

### Fixed

- The plugin no longer keeps running when MiraBox Stream Dock refuses or drops its connection right at start.
- A key or knob whose picture could not be sent (a closed connection) no longer stops later changes from being
  written and the 30-second reads from showing.
- A reading that began before a change no longer briefly shows the old value after the change, and an older
  picture can no longer be sent after a newer one.
- The library opens only a device interface that its discovery found (vendor 3710, a PID of the model table,
  interface 3), also for a `DeviceInfo` made by hand.
- A release now runs the same lint, tests and image check as CI on the tagged commit before it publishes.
- A mouse whose dongle was unplugged fails at once with "no longer connected", without asking the other dongles
  again on every call.
- A key or knob whose first picture cannot be sent no longer leaves its mouse unread, and a change that could not
  be finished after an unexpected error is dropped (and no longer shown as pending) instead of being written later.
- A dongle that is plugged in but cannot be opened (held by another program) fails with "cannot open" without
  asking the other dongles again.
- The 30 ms pause after a write is timed with a fine clock; on Windows it could be shorter before.
- `THIRD_PARTY_LICENSES.txt` in the plugin zip is readable by every user after unzipping on macOS (it was 0600).

## [0.1.0] - 2026-12-22

### Added

- Knob action: the mouse model, the battery (percent, gauge, charging bolt) and one setting in the control
  bar: DPI step (default), polling rate, lift-off distance, profile, debounce time, sleep timer or low-power
  threshold. Turn to change it (stops at the ends), press to read again.
- Key action: the same on a key face. Press for the next or previous DPI step (wrapping around), the next
  polling rate, lift-off distance or profile, to switch motion sync, angle snapping or ripple control, or to
  read again. The key shows the value it changes.
- Several devices: every Pulsar dongle (1K `3710:5402`, 8K `3710:5403` / `3710:5404`) and every mouse on its
  own cable is found; each action follows the first device found or a device chosen in its settings (the
  property inspector lists the connected devices). A cabled mouse and its dongle are shown as one device.
- Label setting: the mouse model (for example `X2H V3`) or `Mouse`.
- `pulsar-mouse`, a command line for Windows, macOS and Linux: `list`, `status` and `set` for every setting
  the library writes, with JSON output, clear exit codes and `--simulator`; a udev rule for Linux.
- `pulsar_mouse`, a Python library for the Pulsar Fusion 1.0.5.4 protocol: the model table (eleven mice,
  wired and wireless), discovery with stable device ids, a typed reading of every setting (battery, profiles,
  DPI table, lift-off, polling rate, angle snapping, ripple, motion sync, debounce, sleep timer, low-power
  threshold, LED effect / brightness / colour, the 8K dongle's status LED, firmware bytes) and a setter for
  each, checked against the model and the connection and read back after writing.
- A layered code base (domain, application, adapters, composition roots) with a test of the dependency rule,
  and tests by layer with branch coverage.
- A write gate: only the documented registers are ever written, and only to mice in the model table; no
  resets, no button bindings, no macros.
- A simulator of several dongles and cabled mice (`PULSAR_MOUSE_SIMULATOR=1`, or `=multi`) for development
  and tests.
- Release files for Windows, macOS and Linux, built and smoke-tested by GitHub Actions with build provenance:
  one Stream Dock plugin zip with the Windows exe and the macOS (Apple silicon) binary, and the command line
  for each system. macOS and Linux are not yet tested with a real mouse.

[Unreleased]: https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Uno-Takashi/MiraBox-Pulsar-Mouse-Plugin/releases/tag/v0.1.0

# Contributing

Thanks for helping! Issues and pull requests are welcome.

## Reporting a mouse or a problem

Open an issue with:

- the mouse model and how it is connected: its dongle (the PID in Device Manager, for example
  `VID_3710&PID_5402`) or its cable,
- the Stream Dock device and software version,
- what you expected and what you saw,
- the end of `%APPDATA%\HotSpot\StreamDock\plugins\com.unotakashi.pulsarmouse.sdPlugin\logs\plugin.log`.

A report that an untested model (Xlite v4, X2 V3, X2A V3, X3, X3 LHD, Feinmann F01, the wired 14xx models),
an 8K dongle or a cabled mouse reads and changes its settings correctly is just as useful as a bug report.
Say which settings you tried (polling rate, lift-off, debounce, ...).

## Pull requests

1. `uv sync`, then make your change with tests (no hardware needed: use `SimulatedBus` and the simulated
   dongles, cables and mice in `src/pulsar_mouse/adapters/simulator/`, or the in-memory fakes in
   `tests/application/fakes.py`). Keep the dependency rule of the layers (`tests/test_architecture.py`).
2. `uv run pytest -q`, `uv run ruff check .` and `uv run ruff format --check .` must pass.
3. If you changed the pictures, run `scripts/make_images.py` and `scripts/screenshots.py` and commit the PNGs.
4. Add a line to `CHANGELOG.md` under *Unreleased* for user-visible changes.
5. Write code, comments and docs in English.

Changes that send new requests to the dongle need a source for the register (see `docs/protocol.md`) and,
for writes, a tested report on real hardware. Writes go only to the registers in `src/pulsar_mouse/domain/gate.py`
(`ALLOWED_WRITES`); resets, button bindings and macros are never written.

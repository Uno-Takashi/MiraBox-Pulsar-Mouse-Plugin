# Third-party notices

Pulsar Mouse Controller includes or is derived from the following MIT-licensed work.

## MiraboxSpace StreamDock-Plugin-SDK

The plugin runtime in `src/pulsar_mouse/adapters/streamdock/runtime/` (WebSocket connection, event dispatch, action base class,
timer, logger) is derived from the Python SDK (`SDPythonSDK`) of
<https://github.com/MiraboxSpace/StreamDock-Plugin-SDK>, commit
`f4195b985c72211476f0268f48db5f2f2a16185b`. It was rewritten and trimmed (see the docstring of
`runtime/plugin.py` for the changes).

```text
MIT License

Copyright (c) 2024 MiraboxSpace

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## AnyByte/XliteMouseControl

The Pulsar library in `src/pulsar_mouse/` (frame layout, registers and their encodings, reply statuses, the
model, dongle and polling tables, the lift-off encodings, discovery and the cable / dongle rule, the write
allowlist and its per-register rules, the read-back checks, and the values offered for debounce, sleep and
low power) follows the reverse engineering documented in <https://github.com/AnyByte/XliteMouseControl>
(`Sources/Dongle.swift`, `Sources/MouseState.swift`, `Sources/TrustGate.swift`, `Sources/Models.swift`,
`Sources/Diagnostics.swift`, `Sources/CLI.swift`, `Sources/UI/SettingsViews.swift`).
No code was copied; the protocol was reimplemented in Python.

```text
MIT License

Copyright (c) 2026 Max Lyaskovskiy

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```

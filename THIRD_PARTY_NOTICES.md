# Third-party notices

Pulsar Mouse Plugin includes or is derived from the following MIT-licensed work.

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

## Bundled in the release binaries

The release binaries (`PulsarMouse.exe` / `PulsarMouse`, the plugin; `pulsar-mouse`, the command line) are
built with PyInstaller and contain, unmodified, the following software under its own licence. Every plugin zip and
command line archive carries this file, [LICENSE](LICENSE) and **THIRD_PARTY_LICENSES.txt**: the full licence and
copyright texts of everything the binaries bundle, with the exact versions, written at build time by
`scripts/licenses.py` from the build environment (the licence files of the installed distributions, Python's
LICENSE.txt, PyInstaller's COPYING.txt) and, for what that environment does not carry (the libraries linked into
Python, the Linux libraries vendored by the hidapi wheel), from the upstream texts in `packaging/licenses/`. Each
library's entry says where its sources are; the Linux libraries the hidapi wheel vendors are AlmaLinux 8 builds, and
their entries name the exact source package of the bundled build (for example
`systemd-239-82.el8_10.20.src.rpm` on vault.almalinux.org). **These source packages are attached to the same GitHub
release as the binaries** (downloaded and verified against AlmaLinux's signed repository metadata when the release
is built). To use other versions of these libraries, build the
binaries yourself from this repository (see docs/development.md, "Building"). On Windows the binaries leave out the
Universal C run-time, which ships with Windows 10 and later.

| Software | Licence | In | Source |
|---|---|---|---|
| Python 3.14 (interpreter and standard library) | Python Software Foundation License 2.0 | all | <https://www.python.org/> |
| Libraries linked into Python: bzip2, XZ Utils (liblzma), Zstandard, HACL\*, zlib-ng (Windows) | bzip2-1.0.6, 0BSD, BSD-3-Clause, MIT, zlib | all | listed with their versions in THIRD_PARTY_LICENSES.txt |
| PyInstaller bootloader | GPL-2.0 with the bootloader exception (the built programs may use any licence) | all | <https://github.com/pyinstaller/pyinstaller> |
| hidapi (cython-hidapi, with libhidapi) | BSD-3-Clause, GPL-3.0 or the original HIDAPI licence, at the user's choice | all | <https://github.com/trezor/cython-hidapi> |
| OpenSSL 3 (Windows: `libssl`, `libcrypto`; elsewhere inside Python's `ssl` / `hashlib` modules) | Apache-2.0 | all | <https://www.openssl.org/> |
| libffi (for `ctypes`) | MIT | all | <https://github.com/libffi/libffi> |
| Microsoft Visual C++ runtime (`VCRUNTIME140.dll`; Windows) | Microsoft Visual C++ Redistributable licence | all on Windows | <https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist> |
| Pillow | MIT-CMU (HPND) | the plugin | <https://github.com/python-pillow/Pillow> |
| Pillow's bundled libraries: FreeType, libjpeg-turbo, libpng, zlib, libwebp, libtiff, Little CMS, OpenJPEG, HarfBuzz, libavif, Brotli, Zstandard, XZ Utils | FreeType Project License (or GPL-2.0), IJG / BSD-3-Clause / zlib, libpng, zlib, BSD-3-Clause, libtiff, MIT, BSD-2-Clause, MIT, BSD-2-Clause, MIT, BSD-3-Clause, 0BSD | the plugin | listed in Pillow's wheel licence file |
| websocket-client | Apache-2.0 | the plugin | <https://github.com/websocket-client/websocket-client> |
| libusb-1.0 (Linux) | LGPL-2.1-or-later | the Linux command line | <https://github.com/libusb/libusb> |
| libudev (systemd; Linux) | LGPL-2.1-or-later | the Linux command line | <https://github.com/systemd/systemd> |
| libblkid, libmount (util-linux; Linux) | LGPL-2.1-or-later | the Linux command line | <https://github.com/util-linux/util-linux> |
| libuuid (util-linux; Linux) | BSD-3-Clause | the Linux command line | <https://github.com/util-linux/util-linux> |
| libselinux (Linux) | public domain | the Linux command line | <https://github.com/SELinuxProject/selinux> |
| PCRE2 (`libpcre2-8`; Linux) | BSD-3-Clause with the PCRE2 exception | the Linux command line | <https://github.com/PCRE2Project/pcre2> |
| libgcc_s (Linux) | GPL-3.0 with the GCC Runtime Library Exception | the Linux command line | <https://gcc.gnu.org/> |

The Linux libraries come with the hidapi wheel (`hidapi.libs`), which links its `hid` module against libusb.

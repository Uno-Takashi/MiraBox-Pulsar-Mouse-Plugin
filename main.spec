# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build of the plugin executable: uv run pyinstaller --noconfirm main.spec
# The name must match CodePath in com.unotakashi.pulsarmouse.sdPlugin/manifest.json.

import sys

a = Analysis(
    ['main.py'],
    pathex=['src'],
    binaries=[],
    datas=[],
    hiddenimports=['hid', 'PIL.ImageFont'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PulsarMouse',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    # No console window on Windows. On macOS a windowed one-file build is deprecated by PyInstaller (it
    # wants an .app bundle); Stream Dock starts the binary itself, so no Terminal window opens there either.
    console=sys.platform != 'win32',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

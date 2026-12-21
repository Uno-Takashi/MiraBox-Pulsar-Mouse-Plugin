"""Run the end-to-end scenario (tests/e2e/test_e2e.py) against the packaged exe instead of main.py.

    uv run python scripts/exe_smoke.py [path/to/PulsarMouse.exe]   (PulsarMouse on macOS and Linux)

Uses the simulated mouse, so it needs no hardware. Fails if PyInstaller left out a module the
plugin loads at run time.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tests.e2e.test_e2e as e2e  # noqa: E402


def main() -> int:
    name = "PulsarMouse.exe" if sys.platform == "win32" else "PulsarMouse"
    exe = (Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / name).resolve()
    if not exe.exists():
        print(f"{exe} not found: build it first (uv run pyinstaller --noconfirm main.spec)", file=sys.stderr)
        return 2

    def command(port: int) -> list[str]:
        return [str(exe), *e2e.plugin_command(port)[2:]]

    e2e.run(command, cwd=exe.parent)
    print("exe end-to-end: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Run the built command line against the simulated mouse: a smoke test of the PyInstaller build.

    uv run python scripts/cli_smoke.py [path/to/pulsar-mouse[.exe]]

Needs no hardware. Fails if the binary does not start, PyInstaller left out a module, or an exit code is wrong.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "pulsar-mouse.exe" if sys.platform == "win32" else "pulsar-mouse"


def main() -> int:
    exe = (Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / NAME).resolve()
    if not exe.exists():
        print(f"{exe} not found: build it first (uv run pyinstaller --noconfirm cli.spec)", file=sys.stderr)
        return 2

    def cli(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(exe), "--simulator", *args], capture_output=True, text=True, timeout=120)

    checks = [
        ("version", subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120), 0),
        ("list", cli("list", "--json"), 0),
        ("status", cli("status", "--json"), 0),
        ("set", cli("set", "polling", "500"), 0),
        ("refused", cli("set", "lod", "1.5"), 6),
    ]
    failed = False
    for name, result, want in checks:
        ok = result.returncode == want
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: exit {result.returncode} {result.stdout.strip()[:80]!r}")
        if not ok:
            print(result.stderr, file=sys.stderr)
    if not failed:
        assert json.loads(checks[1][1].stdout)[0]["name"] == "X2H V3 (1K dongle)"
        assert json.loads(checks[2][1].stdout)["polling_hz"] == 1000
        print("command line smoke test: OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

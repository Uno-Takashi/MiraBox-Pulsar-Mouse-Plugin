"""One version everywhere: pyproject.toml, the plugin's manifest.json and pulsar_mouse._version."""

import json
import tomllib
from pathlib import Path

from pulsar_mouse import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_versions_agree():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    manifest = json.loads((ROOT / "com.unotakashi.pulsarmouse.sdPlugin" / "manifest.json").read_text("utf-8"))
    assert __version__ == project == manifest["Version"]


def test_every_build_uses_uvs_own_python_of_the_pinned_version():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pinned = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
    assert project["tool"]["uv"]["python-preference"] == "only-managed"  # never Homebrew's Python on a macOS runner
    minor = pinned.rsplit(".", 1)[0]
    assert project["project"]["requires-python"].startswith(f">={minor},")
    assert project["tool"]["ruff"]["target-version"] == "py" + minor.replace(".", "")

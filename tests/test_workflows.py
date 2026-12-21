"""The GitHub workflows: a release runs the same checks as CI (lint, tests, images) before it publishes."""

from __future__ import annotations

import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def job(workflow: str, name: str) -> str:
    """The lines of one job (from `  name:` to the next job)."""
    m = re.search(rf"^  {name}:\n(.*?)(?=^  \S|\Z)", text(workflow), re.M | re.S)
    assert m, f"no job {name} in {workflow}"
    return m.group(1)


def test_the_checks_are_one_reusable_workflow():
    t = text("test.yml")
    assert "workflow_call:" in t
    for check in ("uv run ruff check .", "uv run ruff format --check .", "uv run pytest", "scripts/make_images.py"):
        assert check in t, check
    assert "git diff --exit-code" in t


def test_ci_runs_the_checks_and_the_build():
    assert "uses: ./.github/workflows/test.yml" in job("ci.yml", "test")
    assert "coverage-comment: true" in job("ci.yml", "test")
    assert "uses: ./.github/workflows/build.yml" in job("ci.yml", "build")


def test_a_release_publishes_only_after_the_checks_and_the_build():
    assert "uses: ./.github/workflows/test.yml" in job("release.yml", "test")
    needs = re.search(r"needs:\s*\[([^\]]*)\]", job("release.yml", "publish"))
    assert needs and {n.strip() for n in needs.group(1).split(",")} == {"test", "build"}


def test_the_build_writes_and_ships_the_full_licence_texts():
    build = text("build.yml")
    assert "scripts/licenses.py" in build
    assert (
        job("build.yml", "binaries").count("--licenses") == 1 and job("build.yml", "package").count("--licenses") == 2
    )
    assert "THIRD_PARTY_LICENSES-*.txt" in build


def test_the_exact_source_packages_are_attached_to_every_release():
    binaries, package = job("build.yml", "binaries"), job("build.yml", "package")
    publish = job("release.yml", "publish")
    assert "--sources" in binaries and "dist/SOURCES-*.json" in binaries
    fetch = package.index("scripts/sources.py --list dist/SOURCES-linux-x86_64.json --out dist")
    assert fetch < package.index("sha256sum ") and "*.src.rpm > SHA256SUMS.txt" in package
    assert "dist/*.src.rpm" in package
    assert publish.index("sha256sum -c SHA256SUMS.txt") < publish.index("gh release create")
    assert "`*.src.rpm`" in publish

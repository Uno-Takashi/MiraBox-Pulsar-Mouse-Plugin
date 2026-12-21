"""The dependency rule of the layers, checked on the source: inner layers never import outer ones.

domain  <-  application  <-  adapters  <-  composition roots (pulsar_mouse/__init__, library, main, adapters/cli)

- domain imports only the standard library (pure: no I/O, threads, clocks, devices, pictures or sockets)
- application imports the domain and the standard library, never an adapter, hid, PIL or websocket
- render takes plain view models: it imports neither the domain nor the application
- hid and simulator do not import the Stream Dock or render adapters
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "pulsar_mouse"
DOMAIN_STDLIB = {"__future__", "collections", "dataclasses", "enum", "hashlib", "re", "typing"}
APPLICATION_STDLIB = DOMAIN_STDLIB | {"contextlib", "threading"}
THIRD_PARTY = {"hid", "PIL", "websocket", "websockets"}


def module_name(path: Path) -> str:
    parts = path.relative_to(PACKAGE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports(path: Path) -> set[str]:
    """Absolute names of everything a module imports (relative imports resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = module_name(path) if path.name == "__init__.py" else module_name(path).rpartition(".")[0]
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - node.level + 1]
                name = ".".join(base + ([node.module] if node.module else []))
            else:
                name = node.module or ""
            found.add(name)
            found |= {f"{name}.{a.name}" for a in node.names}  # `from . import x` imports the module x
    return found


MODULES = sorted(PACKAGE.rglob("*.py"))


def layer(name: str) -> str:
    parts = name.split(".")
    return parts[1] if len(parts) > 1 else "root"


def top(name: str) -> str:
    return name.split(".")[0]


def test_every_module_is_seen():
    names = {module_name(p) for p in MODULES}
    assert {"pulsar_mouse.domain.models", "pulsar_mouse.application.monitor", "pulsar_mouse.main"} <= names


@pytest.mark.parametrize("path", MODULES, ids=lambda p: module_name(p))
def test_dependency_rule(path):
    name = module_name(path)
    used = imports(path)
    ours = {u for u in used if top(u) == "pulsar_mouse"}
    others = {top(u) for u in used if top(u) != "pulsar_mouse"}
    if layer(name) == "domain":
        assert all(layer(u) == "domain" for u in ours), ours
        assert others <= DOMAIN_STDLIB, others - DOMAIN_STDLIB
    elif layer(name) == "application":
        assert all(layer(u) in ("domain", "application") for u in ours), ours
        assert others <= APPLICATION_STDLIB, others - APPLICATION_STDLIB
    elif name.startswith("pulsar_mouse.adapters.render"):
        assert not {u for u in ours if layer(u) in ("domain", "application")}, ours
    elif name.startswith(("pulsar_mouse.adapters.hid", "pulsar_mouse.adapters.simulator")):
        assert not {
            u for u in ours if u.startswith(("pulsar_mouse.adapters.streamdock", "pulsar_mouse.adapters.render"))
        }
        assert not others & {"PIL", "websocket", "websockets"}


@pytest.mark.parametrize("path", MODULES, ids=lambda p: module_name(p))
def test_inner_layers_use_no_device_picture_or_socket_library(path):
    if layer(module_name(path)) in ("domain", "application"):
        assert not {top(u) for u in imports(path)} & THIRD_PARTY


def test_the_checker_resolves_relative_imports():
    used = imports(PACKAGE / "application" / "monitor.py")
    assert "pulsar_mouse.domain.choices" in used and "pulsar_mouse.application.use_cases" in used
    assert "pulsar_mouse.adapters.render" in imports(PACKAGE / "adapters" / "streamdock" / "presenter.py")

"""The licence generator (scripts/licenses.py): what a build bundles -> name, exact version and full licence text."""

from __future__ import annotations

import importlib.metadata as metadata
import importlib.util
import json
import platform
import sys
from pathlib import Path

import hid
import PIL
import pytest
import websocket

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("licenses", ROOT / "scripts" / "licenses.py")
licenses = importlib.util.module_from_spec(spec)
sys.modules["licenses"] = licenses  # dataclasses look their module up
spec.loader.exec_module(licenses)

HIDAPI_LIBS = Path(hid.__file__).parent / "hidapi.libs"
LIBGCC = Path("/lib/x86_64-linux-gnu/libgcc_s.so.1")


def write_tocs(folder: Path, modules=(), binaries=()) -> Path:
    """PyInstaller-like tables of contents (the same literal format) naming real files of this environment."""
    folder.mkdir(parents=True, exist_ok=True)
    pyz = ("PYZ-00.pyz", [(name, str(path), "PYMODULE") for name, path in modules])
    pkg = (
        "app.pkg",
        {"options": True},
        [("pyi-contents-directory _internal", "", "OPTION")] + [(n, str(p), k) for n, p, k in binaries],
    )
    (folder / "PYZ-00.toc").write_text(repr(pyz), encoding="utf-8")
    (folder / "PKG-00.toc").write_text(repr(pkg), encoding="utf-8")
    return folder


def plugin_like_build(tmp_path: Path) -> Path:
    return write_tocs(
        tmp_path / "build",
        modules=[
            ("PIL.Image", Path(PIL.__file__).parent / "Image.py"),
            ("websocket", Path(websocket.__file__)),
            ("json", Path(json.__file__)),
            ("pulsar_mouse", ROOT / "src" / "pulsar_mouse" / "__init__.py"),
        ],
        binaries=[
            (Path(hid.__file__).name, Path(hid.__file__), "EXTENSION"),
            ("main.py", ROOT / "main.py", "PYSOURCE"),
        ],
    )


def by_name(components):
    return {c.name: c for c in components}


def test_every_bundled_distribution_python_and_the_bootloader_get_their_texts(tmp_path):
    found = by_name(licenses.collect([plugin_like_build(tmp_path)]))
    python = found["Python"]
    assert python.version == platform.python_version()
    assert any("Python Software Foundation" in text for _, text in python.texts)
    assert any("OpenSSL" in text for _, text in python.texts)  # CPython's incorporated software
    pillow, ws, hidapi = found["pillow"], found["websocket-client"], found["hidapi"]
    assert pillow.version == metadata.version("pillow") and "MIT-CMU" in pillow.texts[0][1]
    assert "Apache License" in ws.texts[0][1] and "PIL/Image.py" not in ws.bundled
    assert any("three licenses" in text for _, text in hidapi.texts) and hidapi.version == metadata.version("hidapi")
    assert "wheel" in hidapi.source and "pypi.org/project/hidapi" in hidapi.source
    bootloader = found["PyInstaller bootloader and run-time"]
    assert (
        bootloader.version == metadata.version("pyinstaller") and "GNU GENERAL PUBLIC LICENSE" in bootloader.texts[0][1]
    )
    assert not any("pulsar" in c.name.lower() for c in found.values())  # this project: LICENSE


@pytest.mark.skipif(not HIDAPI_LIBS.is_dir(), reason="the hidapi wheel vendors libraries on Linux only")
def test_vendored_native_libraries_get_their_exact_versions_and_texts(tmp_path):
    libs = sorted(HIDAPI_LIBS.iterdir())
    binaries = [(f"hidapi.libs/{p.name}", p, "BINARY") for p in libs]
    if LIBGCC.exists():
        binaries.append(("libgcc_s.so.1", LIBGCC, "BINARY"))
    found = by_name(licenses.collect([write_tocs(tmp_path / "build", binaries=binaries)]))
    usb = found["libusb"]
    assert usb.version.count(".") == 2 and usb.licence == "LGPL-2.1-or-later"
    assert usb.source == f"https://github.com/libusb/libusb/releases/tag/v{usb.version}"
    assert any("GNU LESSER GENERAL PUBLIC LICENSE" in text for _, text in usb.texts)
    assert found["libblkid (util-linux)"].version[0].isdigit() and found["libudev (systemd)"].version.isdigit()
    assert found["libuuid (util-linux)"].version.endswith("(util-linux, as libblkid next to it)")
    assert found["PCRE2"].version[0].isdigit() and "el8" in found["libselinux"].version
    text = licenses.render(list(found.values()), "linux-x86_64", "Pulsar Mouse Plugin", "1.2.3")
    assert "(the same text as given for" in text  # the LGPL text is written once
    if LIBGCC.exists():
        assert "GCC RUNTIME LIBRARY EXCEPTION" in text


def test_a_bundled_distribution_without_a_licence_fails(tmp_path, monkeypatch, capsys):
    build = plugin_like_build(tmp_path)
    original = licenses.licence_texts
    monkeypatch.setattr(licenses, "licence_texts", lambda d: [] if d.metadata["Name"] == "pillow" else original(d))
    with pytest.raises(licenses.MissingLicence, match="pillow .* has no licence file"):
        licenses.collect([build])
    assert licenses.main(["--build", str(build), "--platform", "x", "--out", str(tmp_path / "out.txt")]) == 1
    assert "licences: the bundled distribution pillow" in capsys.readouterr().err
    assert not (tmp_path / "out.txt").exists()


def test_an_unknown_native_library_fails(tmp_path):
    stray = tmp_path / "elsewhere" / "libmystery.so.1"
    stray.parent.mkdir()
    stray.write_bytes(b"\x7fELF")
    build = write_tocs(tmp_path / "build", binaries=[("libmystery.so.1", stray, "BINARY")])
    with pytest.raises(licenses.MissingLicence, match="without a licence text"):
        licenses.collect([build])


def test_a_build_without_tables_of_contents_fails(tmp_path):
    with pytest.raises(licenses.MissingLicence, match="not found"):
        licenses.collect([tmp_path])
    with pytest.raises(licenses.MissingLicence, match="packaging/licenses/nope.txt"):
        licenses.text_of("nope.txt")


def test_licence_files_without_a_license_file_header():
    class Fake:
        metadata = {"Name": "fake"}
        files = ["fake-1.0.dist-info/METADATA", "fake-1.0.dist-info/COPYING", "fake/__init__.py"]

        def read_text(self, name):
            return {"COPYING": "the text"}.get(name)

    class Meta(dict):
        def get_all(self, key):
            return None

    fake = Fake()
    fake.metadata = Meta(Name="fake")
    assert licenses.licence_texts(fake) == [("COPYING", "the text")]


def test_the_licence_summary():
    class Meta(dict):
        def get_all(self, key):
            return ["License :: OSI Approved :: MIT License"] if key == "Classifier" else None

    class Fake:
        metadata = Meta()

    assert licenses.licence_summary(Fake()) == "MIT License"
    Fake.metadata = Meta(License="x " * 100)
    assert licenses.licence_summary(Fake()).endswith("...") and len(licenses.licence_summary(Fake())) <= 120


def test_python_components_follow_what_was_built_in_or_bundled(monkeypatch):
    found = by_name(licenses.python_components({"_lzma"}, (), windows=True))
    assert "XZ Utils (liblzma)" in found and "libuuid (util-linux)" not in found and "bzip2" not in found
    found = by_name(licenses.python_components(set(), ("_uuid", "readline"), windows=False))
    assert "libuuid (util-linux)" in found and found["libedit"].version.startswith("as built into Python")

    def broken():
        raise ImportError("no such module")

    item = licenses.Linked("Thing", "_thing", "MIT", ("hacl.txt",), "https://example.org", broken)
    monkeypatch.setattr(licenses, "LINKED", (item,))
    assert by_name(licenses.python_components({"_thing"}, (), False))["Thing"].version.startswith("as built")


def test_python_needs_its_licence(monkeypatch, tmp_path):
    monkeypatch.setattr(licenses.sysconfig, "get_paths", lambda: {"stdlib": str(tmp_path)})
    monkeypatch.setattr(licenses.sys, "base_prefix", str(tmp_path))
    with pytest.raises(licenses.MissingLicence, match="LICENSE.txt"):
        licenses.python_licence()


def test_native_versions_that_cannot_be_read(tmp_path, monkeypatch):
    lib = tmp_path / "libusb-1.0.so.0"
    lib.write_bytes(b"not a library")
    assert licenses.native_component(lib).version == "not recorded in the library"
    uuid = tmp_path / "libuuid-1.so.1"
    uuid.write_bytes(b"x")
    assert licenses.native_component(uuid).version == "not recorded in the library"  # no libblkid next to it
    assert licenses.scan(lib, rb"systemd (\d+)") == ""
    monkeypatch.setattr(licenses.shutil, "which", lambda name: None)
    assert licenses.system_package_version(lib) == ""


def test_system_package_versions(monkeypatch):
    class Done:
        def __init__(self, code, out):
            self.returncode, self.stdout = code, out

    answers = iter([Done(0, "libgcc-s1:amd64: /lib/x86_64-linux-gnu/libgcc_s.so.1\n"), Done(0, "16.1-1\n")])
    monkeypatch.setattr(licenses.shutil, "which", lambda name: "/usr/bin/dpkg")
    monkeypatch.setattr(licenses.subprocess, "run", lambda *a, **k: next(answers))
    assert licenses.system_package_version(Path("/lib/libgcc_s.so.1")) == "libgcc-s1 16.1-1"
    monkeypatch.setattr(licenses.subprocess, "run", lambda *a, **k: Done(1, ""))
    assert licenses.system_package_version(Path("/lib/libgcc_s.so.1")) == ""


def test_render_and_main(tmp_path):
    c = licenses.Component(
        "Thing", "1.0", "MIT", "https://example.org", [("LICENSE", "same")], {f"m{i}" for i in range(9)}
    )
    d = licenses.Component("Other", "2.0", "MIT", "https://example.org", [("COPYING", "same")])
    text = licenses.render([c, d], "linux-x86_64", "Pulsar Mouse Plugin", "1.2.3")
    assert text.startswith("Third-party licences of the Pulsar Mouse Plugin 1.2.3 binaries for linux-x86_64")
    assert "and 1 more" in text and "(the same text as given for Thing (LICENSE) above)" in text
    assert licenses.project_info() == ("Pulsar Mouse Plugin for MiraBox Stream Dock", licenses.project_info()[1])
    out = tmp_path / "dist" / "THIRD_PARTY_LICENSES-test.txt"
    build = plugin_like_build(tmp_path)
    assert licenses.main(["--build", str(build), "--platform", sys.platform, "--out", str(out)]) == 0
    written = out.read_text(encoding="utf-8")
    assert f"binaries for {sys.platform}" in written and "pillow" in written

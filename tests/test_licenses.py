"""The licence generator (scripts/licenses.py): what a build bundles -> name, exact version and full licence text."""

from __future__ import annotations

import importlib.metadata as metadata
import importlib.util
import json
import platform
import re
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
    assert re.match(r"\d+\.\d+\.\d+ \(AlmaLinux 8 build libusbx-\d", usb.version) and usb.licence == "LGPL-2.1-or-later"
    vault = "https://vault.almalinux.org/8.10/BaseOS/Source/Packages/libusbx-"
    assert usb.source.startswith("https://github.com/libusb/libusb/releases/tag/v") and vault in usb.source
    assert any("GNU LESSER GENERAL PUBLIC LICENSE" in text for _, text in usb.texts)
    for name, srpm in (
        ("libudev (systemd)", "systemd-"),
        ("libblkid (util-linux)", "util-linux-"),
        ("PCRE2", "pcre2-"),
    ):
        assert (
            f"/BaseOS/Source/Packages/{srpm}" in found[name].source
            and "(attached to the release)" in found[name].source
        )
    assert "(util-linux, as libblkid next to it)" in found["libuuid (util-linux)"].version
    assert "el8" in found["libselinux"].version and "Theodore Ts'o" in found["libuuid (util-linux)"].texts[0][1]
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
    found = by_name(licenses.python_components({"_zstd"}, ("zlib",), windows=False))
    assert "zlib-ng" not in found  # only Windows builds of Python use it
    zstd = found["Zstandard (libzstd)"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", zstd.version) and "Meta Platforms" in zstd.texts[0][1]
    assert "Yuta Mori" in zstd.texts[0][1]  # libdivsufsort-lite, inside libzstd
    zlib_ng = by_name(licenses.python_components(set(), ("zlib",), windows=True))["zlib-ng"]
    assert "Jean-loup Gailly and Mark Adler" in zlib_ng.texts[0][1]

    def broken():
        raise ImportError("no such module")

    item = licenses.Linked("Thing", ("_thing",), "MIT", ("hacl.txt",), "https://example.org", broken)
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
    dll = tmp_path / "vcruntime140.dll"
    dll.write_bytes(b"not a PE file")
    assert licenses.native_component(dll).version == "not recorded in the library"
    uuid = tmp_path / "libuuid-1.so.1"
    uuid.write_bytes(b"\0libuuid.so.1.3.0-2.32.1-46.el8.x86_64.debug\0")
    assert licenses.native_component(uuid).version.startswith("2.32.1 (AlmaLinux 8")  # from the debug link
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


# --- builds of other systems: Windows- and macOS-style tables of contents ------------------------------------


def owned(monkeypatch, files: dict[Path, str]) -> None:
    """Let files that do not exist here (Windows / macOS builds of the wheels) belong to installed distributions."""
    real = licenses.owners()
    fake = {**real, **{licenses.norm(path): metadata.distribution(dist) for path, dist in files.items()}}
    monkeypatch.setattr(licenses, "owners", lambda: fake)


BASE = Path(sys.base_prefix)
PIL_DIR = Path(PIL.__file__).parent


def windows_entries():
    pyd = PIL_DIR / "_imaging.cp314-win_amd64.pyd"
    hid_pyd = Path(hid.__file__).parent / "hid.cp314-win_amd64.pyd"
    return (
        {pyd: "pillow", hid_pyd: "hidapi"},
        [
            ("python314.dll", BASE / "python314.dll", "BINARY"),
            ("VCRUNTIME140.dll", BASE / "vcruntime140.dll", "BINARY"),
            ("libcrypto-3-x64.dll", BASE / "DLLs" / "libcrypto-3-x64.dll", "BINARY"),
            ("libffi-8.dll", BASE / "DLLs" / "libffi-8.dll", "BINARY"),
            ("_ssl.pyd", BASE / "DLLs" / "_ssl.pyd", "EXTENSION"),
            ("_lzma.pyd", BASE / "DLLs" / "_lzma.pyd", "EXTENSION"),
            ("_bz2.pyd", BASE / "DLLs" / "_bz2.pyd", "EXTENSION"),
            ("_uuid.pyd", BASE / "DLLs" / "_uuid.pyd", "EXTENSION"),
            ("PIL\\_imaging.cp314-win_amd64.pyd", pyd, "EXTENSION"),
            ("hid.cp314-win_amd64.pyd", hid_pyd, "EXTENSION"),
        ],
    )


def test_a_windows_build(tmp_path, monkeypatch):
    files, binaries = windows_entries()
    owned(monkeypatch, files)
    build = write_tocs(tmp_path / "build", modules=[("json", Path(json.__file__))], binaries=binaries)
    found = by_name(licenses.collect([build], windows=True, builtins=("_sha2", "zlib")))
    assert {"Python", "XZ Utils (liblzma)", "bzip2", "HACL*", "pillow", "hidapi"} <= set(found)
    assert "libuuid (util-linux)" not in found  # Windows' _uuid uses the system's RPC library
    assert "zlib-ng" in found  # built into python314.dll
    assert "PIL\\_imaging.cp314-win_amd64.pyd" in found["pillow"].bundled


def test_a_windows_build_reports_every_library_without_a_licence(tmp_path, monkeypatch):
    files, binaries = windows_entries()
    owned(monkeypatch, files)
    jdk = tmp_path / "jdk" / "bin"
    binaries += [
        ("api-ms-win-core-console-l1-1-0.dll", jdk / "api-ms-win-core-console-l1-1-0.dll", "BINARY"),
        ("ucrtbase.dll", jdk / "ucrtbase.dll", "BINARY"),
        ("_tkinter.pyd", BASE / "DLLs" / "_tkinter.pyd", "EXTENSION"),
        ("tk86t.dll", BASE / "DLLs" / "tk86t.dll", "BINARY"),
        ("msvcp140.dll", tmp_path / "System32" / "msvcp140.dll", "BINARY"),
    ]
    build = write_tocs(tmp_path / "build", binaries=binaries)
    with pytest.raises(licenses.MissingLicence) as e:
        licenses.collect([build], windows=True)
    lines = str(e.value).splitlines()
    assert len(lines) == 5
    assert sum("Universal C run-time" in line for line in lines) == 2
    assert any("_tkinter extension" in line for line in lines) and any("tk86t.dll" in line for line in lines)
    assert any("msvcp140.dll" in line and "without a licence text" in line for line in lines)


def test_a_vc_runtime_from_outside_python_is_the_microsoft_runtime(tmp_path):
    dll = tmp_path / "System32" / "VCRUNTIME140.dll"
    dll.parent.mkdir()
    info = (0xFEEF04BD).to_bytes(4, "little") + (0x10000).to_bytes(4, "little")
    info += ((14 << 16) | 38).to_bytes(4, "little") + ((33135 << 16) | 0).to_bytes(4, "little")
    dll.write_bytes(b"MZ" + b"\0" * 100 + info + b"\0" * 40)
    component = licenses.native_component(dll)
    assert component.name == "Microsoft Visual C++ run-time" and component.version == "14.38.33135.0"
    assert "Microsoft Distributable Code" in component.texts[0][1]
    assert licenses.pe_version(tmp_path / "System32" / "VCRUNTIME140.dll") == "14.38.33135.0"
    (tmp_path / "plain.dll").write_bytes(b"MZ")
    assert licenses.pe_version(tmp_path / "plain.dll") == ""


def test_a_macos_build(tmp_path, monkeypatch):
    jpeg = PIL_DIR / ".dylibs" / "libjpeg.62.4.0.dylib"
    so = Path(hid.__file__).parent / "hid.cpython-314-darwin.so"
    owned(monkeypatch, {jpeg: "pillow", so: "hidapi"})
    binaries = [
        ("libpython3.14.dylib", BASE / "lib" / "libpython3.14.dylib", "BINARY"),
        ("PIL/.dylibs/libjpeg.62.4.0.dylib", jpeg, "BINARY"),  # covered by Pillow's licence file
        ("hid.cpython-314-darwin.so", so, "EXTENSION"),
    ]
    found = by_name(licenses.collect([write_tocs(tmp_path / "build", binaries=binaries)], windows=False))
    assert "PIL/.dylibs/libjpeg.62.4.0.dylib" in found["pillow"].bundled and "hidapi" in found


def test_a_macos_build_reports_libraries_without_a_licence(tmp_path, monkeypatch):
    vendored = Path(hid.__file__).parent / "hidapi.dylibs" / ".dylibs" / "libfoo.1.dylib"
    owned(monkeypatch, {vendored: "hidapi"})
    binaries = [
        ("hidapi/.dylibs/libfoo.1.dylib", vendored, "BINARY"),  # vendored by a wheel whose licence does not cover it
        ("libssl.3.dylib", tmp_path / "usr" / "local" / "lib" / "libssl.3.dylib", "BINARY"),
        ("_dbm.cpython-314-darwin.so", BASE / "lib" / "python3.14" / "lib-dynload" / "_dbm.so", "EXTENSION"),
    ]
    with pytest.raises(licenses.MissingLicence) as e:
        licenses.collect([write_tocs(tmp_path / "build", binaries=binaries)], windows=False)
    text = str(e.value)
    assert "libfoo.1.dylib" in text and "libssl.3.dylib" in text and "_dbm extension" in text


def test_an_unowned_file_in_the_repository_is_not_skipped(tmp_path):
    stray = ROOT / ".venv" / "lib" / "unowned-library.so"
    build = write_tocs(tmp_path / "build", binaries=[("unowned-library.so", stray, "BINARY")])
    with pytest.raises(licenses.MissingLicence, match="unowned-library.so"):
        licenses.collect([build])


def test_files_of_the_python_installation():
    stdlib = licenses.norm(licenses.sysconfig.get_paths()["stdlib"])
    part = licenses.python_part
    assert part("json.py", "PYMODULE", stdlib, stdlib) == (None, None)
    assert part("x.txt", "DATA", licenses.norm(Path(stdlib) / "email" / "x.txt"), stdlib) == (None, None)
    assert part("tk.tcl", "DATA", licenses.norm(Path(stdlib) / "tkinter" / "tk.tcl"), stdlib)[0]
    assert part("x.dat", "DATA", licenses.norm(BASE / "share" / "x.dat"), stdlib)[0]
    assert part("Info.plist", "DATA", licenses.norm(BASE / "Resources" / "Info.plist"), stdlib) == (None, None)
    assert "_crypt extension links code" in part("_crypt.so", "EXTENSION", "", stdlib)[0]
    assert part("_bisect.cpython-314-x86_64-linux-gnu.so", "EXTENSION", "", stdlib) == (None, "_bisect")
    assert part("libpython3.14.so.1.0", "BINARY", "", stdlib) == (None, None)
    assert part("libsqlite3.so.0", "BINARY", "", stdlib) == (None, "_sqlite3")
    assert part("libtcl9.0.so", "BINARY", "", stdlib)[0]


def test_the_enterprise_linux_build_of_a_library(tmp_path):
    lib = tmp_path / "libudev-x.so.1.6.11"
    lib.write_bytes(b"\0libudev.so.1.6.11-239-82.el8_10.20.x86_64.debug\0")
    assert licenses.el_package(lib) == ("239", "82.el8_10.20", "8")
    component = licenses.native_component(lib)
    assert component.version == "239 (AlmaLinux 8 build systemd-239-82.el8_10.20)"
    assert (
        "https://vault.almalinux.org/8.10/BaseOS/Source/Packages/systemd-239-82.el8_10.20.src.rpm" in component.source
    )
    assert component.source.startswith("https://github.com/systemd/systemd/releases/tag/v239;")
    plain = tmp_path / "libudev-y.so.1"
    plain.write_bytes(b"no debug link")
    assert licenses.el_package(plain) is None


@pytest.mark.parametrize(
    ("name", "link", "package"),
    [
        ("libusb-1.0-a.so.0", b"libusb-1.0.so.0.2.0-1.0.23-4.el8.x86_64.debug", "libusbx-1.0.23-4.el8.src.rpm"),
        ("libblkid-b.so.1", b"libblkid.so.1.1.0-2.32.1-46.el8.x86_64.debug", "util-linux-2.32.1-46.el8.src.rpm"),
        ("libudev-c.so.1", b"libudev.so.1.6.11-239-82.el8.x86_64.debug", "systemd-239-82.el8.src.rpm"),
        ("libpcre2-8-d.so.0", b"libpcre2-8.so.0.7.1-10.32-3.el8_6.x86_64.debug", "pcre2-10.32-3.el8_6.src.rpm"),
    ],
)
def test_first_release_and_older_update_builds_come_from_the_last_almalinux_8_vault(tmp_path, name, link, package):
    """A package unchanged since 8.0 ("-4.el8") or last updated in 8.6 ("el8_6"): the 8.10 vault lists it too."""
    lib = tmp_path / name
    lib.write_bytes(b"\0" + link + b"\0")
    component = licenses.native_component(lib)
    assert component.package["file"] == package
    assert component.package["repository"] == "https://vault.almalinux.org/8.10/BaseOS/Source/"


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (b"no debug link", "names no Enterprise Linux build"),
        (b"\0libudev.so.1.7.2-252-46.el9_6.x86_64.debug\0", "names an el9 build"),
        (b"\0libudev.so.1.6.11-239-82.fc28.x86_64.debug\0", "names no Enterprise Linux build"),
    ],
)
def test_an_enterprise_linux_library_without_a_known_build_fails(tmp_path, content, why):
    """Fail closed: no release goes out without the exact source package of an LGPL library."""
    lib = tmp_path / "libudev-x.so.1"
    lib.write_bytes(content)
    with pytest.raises(licenses.MissingLicence, match=why):
        licenses.native_component(lib)


def test_main_prints_every_problem(tmp_path, capsys):
    build = write_tocs(
        tmp_path / "build",
        binaries=[
            ("libone.so", tmp_path / "x" / "libone.so", "BINARY"),
            ("libtwo.so", tmp_path / "x" / "libtwo.so", "BINARY"),
        ],
    )
    assert licenses.main(["--build", str(build), "--platform", "x", "--out", str(tmp_path / "out.txt")]) == 1
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 2 and all(line.startswith("licences: ") for line in err)


def test_a_file_a_package_wrote_into_its_own_folder_belongs_to_it(tmp_path):
    """comtypes writes comtypes/gen/__init__.py at run time: it is not in its RECORD but it is comtypes'."""
    generated = PIL_DIR / "gen" / "__init__.py"
    stray = Path(PIL.__file__).parents[1] / "stray_module.py"  # site-packages itself: nobody's
    build = write_tocs(tmp_path / "build", modules=[("PIL.gen", generated)])
    assert "PIL.gen" in by_name(licenses.collect([build]))["pillow"].bundled
    build = write_tocs(tmp_path / "build2", modules=[("stray_module", stray)])
    with pytest.raises(licenses.MissingLicence, match="no installed distribution owns"):
        licenses.collect([build])


# --- the real file lists of CI's interpreters ------------------------------------------------------------------

DATA = Path(__file__).parent / "data"
CPYTHON_3_14_11_BUILTINS = (  # sys.builtin_module_names of uv's CPython 3.14.11 (Linux)
    "_abc _ast _asyncio _codecs _collections _contextvars _datetime _functools _hashlib _imp _io _locale _opcode "
    "_operator _signal _sre _ssl _stat _string _suggestions _symtable _sysconfig _thread _tokenize _tracemalloc "
    "_types _typing _warnings _weakref atexit builtins errno faulthandler gc itertools marshal posix pwd sys time"
).split()


def real_build(tmp_path: Path, listing: str) -> Path:
    """A build whose Python files are the real list of an interpreter, laid onto this interpreter's installation."""
    binaries = []
    for line in (DATA / listing).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            kind, relative = line.split("\t")
            binaries.append((relative.rsplit("/", 1)[-1], BASE / relative, kind))
    return write_tocs(tmp_path / "build", modules=[("json", Path(json.__file__))], binaries=binaries)


def test_the_real_linux_build_with_uvs_cpython_3_14_11(tmp_path):
    """CI's Linux leg: 35 standard modules ship as separate files in lib-dynload; all are Python's own."""
    build = real_build(tmp_path, "python-files-linux-cpython-3.14.11.txt")
    found = by_name(licenses.collect([build], windows=False, builtins=CPYTHON_3_14_11_BUILTINS))
    assert set(found) == PYTHON_PARTS
    assert "_md5" in next(iter(found["HACL*"].bundled)) and "SQLite" not in found


def test_a_mac_build_with_the_python_org_framework_3_12_10(tmp_path):
    """Not a CI case: building on a Mac with python.org's installer (a real list, from when CI used its 3.12.10). The
    framework library, its Info.plist and OpenSSL libraries, and lib-dynload extensions."""
    build = real_build(tmp_path, "python-files-macos-python.org-3.12.10.txt")
    found = by_name(licenses.collect([build], windows=False, builtins=("_abc", "posix", "sys")))
    assert {"Python", "HACL*", "XZ Utils (liblzma)", "bzip2"} <= set(found)


CPYTHON_3_14_11_WINDOWS_BUILTINS = (  # sys.builtin_module_names of uv's CPython 3.14.11 (Windows)
    "_abc _ast _bisect _blake2 _codecs _codecs_cn _codecs_hk _codecs_iso2022 _codecs_jp _codecs_kr _codecs_tw "
    "_collections _contextvars _csv _datetime _functools _heapq _hmac _imp _interpchannels _interpqueues "
    "_interpreters _io _json _locale _lsprof _md5 _multibytecodec _opcode _operator _pickle _random _sha1 _sha2 "
    "_sha3 _signal _sre _stat _statistics _string _struct _suggestions _symtable _sysconfig _thread _tokenize "
    "_tracemalloc _types _typing _warnings _weakref _winapi array atexit binascii builtins cmath errno "
    "faulthandler gc itertools marshal math mmap msvcrt nt sys time winreg xxsubtype zlib"
).split()
# what CI's licence files list for Python (and the bootloader every build has)
PYTHON_PARTS = {
    "Python",
    "HACL*",
    "XZ Utils (liblzma)",
    "Zstandard (libzstd)",
    "bzip2",
    "PyInstaller bootloader and run-time",
}


def test_the_real_windows_build_of_ci_with_uvs_cpython_3_14_11(tmp_path):
    """CI's Windows leg: the files of Python's installation in the binaries run 53273913775 built."""
    build = real_build(tmp_path, "python-files-windows-cpython-3.14.11.txt")
    found = by_name(licenses.collect([build], windows=True, builtins=CPYTHON_3_14_11_WINDOWS_BUILTINS))
    assert set(found) == PYTHON_PARTS | {"zlib-ng"}
    assert "_md5" in next(iter(found["HACL*"].bundled))  # built in on Windows


def test_the_real_macos_build_of_ci_with_uvs_cpython_3_14_11(tmp_path):
    """CI's macOS leg: the files of Python's installation in the binaries run 53273913775 built."""
    build = real_build(tmp_path, "python-files-macos-cpython-3.14.11.txt")
    found = by_name(licenses.collect([build], windows=False, builtins=("_abc", "posix", "sys")))
    assert set(found) == PYTHON_PARTS


def test_standard_modules_that_link_code_without_a_text_here_are_refused(tmp_path):
    dynload = BASE / "lib" / "python3.14" / "lib-dynload"
    names = (
        "_tkinter",
        "_dbm",
        "_gdbm",
        "_crypt",
        "nis",
        "_testcapi",
        "_ctypes_test",
        "xxlimited_35",
        "_xxsubinterpreters",
    )
    binaries = [(f"{m}.so", dynload / f"{m}.cpython-314-x86_64-linux-gnu.so", "EXTENSION") for m in names]
    with pytest.raises(licenses.MissingLicence) as e:
        licenses.collect([write_tocs(tmp_path / "build", binaries=binaries)], windows=False)
    assert len(str(e.value).splitlines()) == len(names)


def test_readline_on_gnu_readline_is_refused():
    stdlib = licenses.norm(licenses.sysconfig.get_paths()["stdlib"])
    assert "GNU readline" in licenses.python_part("readline.so", "EXTENSION", "", stdlib, libedit=False)[0]
    assert licenses.python_part("readline.so", "EXTENSION", "", stdlib, libedit=True) == (None, "readline")
    assert isinstance(licenses.readline_is_libedit(), bool)


def test_the_package_folder_rule_is_only_for_python_modules_of_one_distribution(tmp_path, monkeypatch):
    """A native library a package folder holds outside its RECORD is nobody's; so is a module in a shared folder."""
    copy = Path(websocket.__file__).parent / "libopenssl-copy.so.3"
    build = write_tocs(tmp_path / "build", binaries=[("websocket/libopenssl-copy.so.3", copy, "BINARY")])
    with pytest.raises(licenses.MissingLicence, match="libopenssl-copy.so.3"):
        licenses.collect([build])
    shared = licenses.norm(PIL_DIR)
    real = licenses.package_dirs()
    monkeypatch.setattr(
        licenses, "package_dirs", lambda: {**real, shared: real[shared] + [metadata.distribution("hidapi")]}
    )
    build = write_tocs(tmp_path / "build2", modules=[("PIL.generated", PIL_DIR / "generated.py")])
    with pytest.raises(licenses.MissingLicence, match="no installed distribution owns"):
        licenses.collect([build])


def test_the_source_packages_to_attach(tmp_path):
    libudev = tmp_path / "libudev-x.so.1.6.11"
    libudev.write_bytes(b"\0libudev.so.1.6.11-239-82.el8_10.20.x86_64.debug\0")
    blkid = tmp_path / "libblkid-y.so.1.1.0"
    blkid.write_bytes(b"\0libblkid.so.1.1.0-2.32.1-48.el8_10.x86_64.debug\0")
    mount = tmp_path / "libmount-z.so.1.1.0"
    mount.write_bytes(b"\0libmount.so.1.1.0-2.32.1-48.el8_10.x86_64.debug\0")
    components = [licenses.native_component(p) for p in (libudev, blkid, mount)]
    packages = licenses.source_packages(components)
    assert [p["file"] for p in packages] == ["systemd-239-82.el8_10.20.src.rpm", "util-linux-2.32.1-48.el8_10.src.rpm"]
    assert packages[1]["components"] == ["libblkid (util-linux)", "libmount (util-linux)"]
    assert packages[0]["repository"] == "https://vault.almalinux.org/8.10/BaseOS/Source/"
    assert "(attached to the release)" in components[0].source


def test_main_writes_the_sources_list(tmp_path):
    build = plugin_like_build(tmp_path)
    out, listing = tmp_path / "L.txt", tmp_path / "SOURCES.json"
    assert licenses.main(["--build", str(build), "--platform", "x", "--out", str(out), "--sources", str(listing)]) == 0
    assert json.loads(listing.read_text()) == []  # nothing vendored with a recorded build in this one


def test_the_framework_info_plist_on_a_case_folded_path():
    """Windows folds the case of paths (os.path.normcase): the framework's Info.plist is still known."""
    stdlib = licenses.norm(licenses.sysconfig.get_paths()["stdlib"])
    folded = str(BASE / "Resources" / "Info.plist").lower()
    assert licenses.python_part("info.plist", "DATA", folded, stdlib) == (None, None)

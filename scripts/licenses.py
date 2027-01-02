"""Write THIRD_PARTY_LICENSES.txt: the full licence texts of everything a PyInstaller build bundles.

    uv run python scripts/licenses.py --platform windows-x86_64 --build build/main --build build/cli \\
        --out dist/THIRD_PARTY_LICENSES-windows-x86_64.txt

Run it with the interpreter that built the binaries, after PyInstaller. What the binaries contain comes from
PyInstaller's tables of contents (`PYZ-00.toc`, `PKG-00.toc` in each build folder), and every file there is traced
to where it came from:

- the Python installation: Python's own LICENSE.txt (from the build interpreter), CPython's licences for the software
  it incorporates (packaging/licenses/cpython-incorporated.txt: OpenSSL, expat, libffi, zlib, libmpdec, ...), and the
  libraries this Python build links in that CPython does not list (bzip2, XZ, Zstandard, zlib-ng, SQLite, HACL*,
  libuuid, ncurses, libedit; from packaging/licenses, versions from the interpreter where it reports them);
- an installed distribution (hidapi, Pillow, websocket-client, PyInstaller's run-time modules): the licence
  files in its installed metadata (`License-File`, `*.dist-info/licenses`). Pillow's covers the libraries its wheels
  bundle;
- a native library that a wheel vendors without its licence (`hidapi.libs` on Linux) or that PyInstaller collects
  from the system (`libgcc_s`): the texts in packaging/licenses, the exact version read from the library itself, and
  where its sources are;
- this project: its own LICENSE, already in every archive.

The PyInstaller bootloader is always listed (COPYING.txt of the installed PyInstaller). Fails (exit 1) when anything
bundled has no licence text. packaging/licenses holds only texts the build environment does not ship: uv's Python
builds carry no licences for the libraries linked into them, and auditwheel does not copy the licences of the
libraries it vendors.
"""

from __future__ import annotations

import argparse
import ast
import ctypes
import hashlib
import importlib
import importlib.metadata as metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXTS = ROOT / "packaging" / "licenses"
TOCS = ("PYZ-00.toc", "PKG-00.toc")
KINDS = {"PYMODULE", "PYSOURCE", "EXTENSION", "BINARY", "DATA"}
VENDORED_COVERED = {"pillow"}  # distributions whose licence file covers the libraries their wheels vendor
LICENCE_FILE = re.compile(r"^(licen[cs]e|copying|notice|authors)", re.IGNORECASE)
RULE = "=" * 100


class MissingLicence(Exception):
    """Something bundled has no licence text."""


@dataclass
class Component:
    name: str
    version: str
    licence: str
    source: str
    texts: list[tuple[str, str]] = field(default_factory=list)  # (title, full text)
    bundled: set[str] = field(default_factory=set)  # what of it is in the binaries
    package: dict[str, str] | None = None  # the exact source package of this build, attached to every release


def norm(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def text_of(name: str) -> str:
    path = TEXTS / name
    if not path.is_file():
        raise MissingLicence(f"packaging/licenses/{name} is missing")
    return path.read_text(encoding="utf-8")


# --- what was bundled ----------------------------------------------------------------------------------------


def toc_entries(build_dirs: Iterable[Path]) -> list[tuple[str, str, str]]:
    """Every (name, source path, kind) of the PyInstaller tables of contents in `build_dirs`."""
    found: set[tuple[str, str, str]] = set()
    for build in build_dirs:
        for toc in TOCS:
            path = Path(build) / toc
            if not path.is_file():
                raise MissingLicence(f"{path} not found: build the binary first")
            stack = [ast.literal_eval(path.read_text(encoding="utf-8"))]
            while stack:
                item = stack.pop()
                if isinstance(item, (list, tuple)):
                    if len(item) == 3 and all(isinstance(x, str) for x in item) and item[2] in KINDS:
                        if item[1]:
                            found.add((item[0], item[1], item[2]))
                    else:
                        stack.extend(item)
    return sorted(found)


def owners() -> dict[str, metadata.Distribution]:
    """Every file of every installed distribution, by its normalised path."""
    files: dict[str, metadata.Distribution] = {}
    for dist in metadata.distributions():
        for f in dist.files or []:
            files[norm(dist.locate_file(f))] = dist
    return files


def package_dirs() -> dict[str, list[metadata.Distribution]]:
    """The package folders of the installed distributions (site-packages/<package>) and who claims each."""
    dirs: dict[str, list[metadata.Distribution]] = {}
    for dist in metadata.distributions():
        tops = {Path(str(f)).parts[0] for f in dist.files or [] if len(Path(str(f)).parts) > 1}
        for top in tops:
            if not top.endswith((".dist-info", ".data")) and top != "..":
                dirs.setdefault(norm(dist.locate_file(top)), []).append(dist)
    return dirs


def owner_of(
    path: str, kind: str, owner: dict[str, metadata.Distribution], dirs: dict[str, list[metadata.Distribution]]
) -> metadata.Distribution | None:
    """The distribution a bundled file belongs to: by RECORD; else, for a Python module only, by the package folder
    it is in when exactly one distribution claims that folder (comtypes writes comtypes/gen/__init__.py at run time,
    so it is not in its RECORD). A native library outside every RECORD never belongs to a distribution."""
    if path in owner:
        return owner[path]
    if kind not in ("PYMODULE", "PYSOURCE"):
        return None
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if parent in dirs:
            claimants = dirs[parent]
            return claimants[0] if len(claimants) == 1 else None
        parent = os.path.dirname(parent)
    return None


def is_vendored(path: Path) -> bool:
    """A native library a wheel carries next to its package (auditwheel / delvewheel `*.libs`, delocate `.dylibs`)."""
    return path.parent.name.endswith(".libs") or path.parent.name == ".dylibs"


# --- distributions -------------------------------------------------------------------------------------------


def licence_texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    """The licence files of an installed distribution (License-File, else the licence-like files of its metadata)."""
    texts = []
    for name in dist.metadata.get_all("License-File") or []:
        for candidate in (f"licenses/{name}", name):
            text = dist.read_text(candidate)
            if text:
                texts.append((name, text))
                break
    if not texts:
        for f in dist.files or []:
            if ".dist-info" in str(f) and LICENCE_FILE.match(Path(str(f)).name):
                text = dist.read_text(str(Path(*Path(str(f)).parts[1:])))
                if text:
                    texts.append((Path(str(f)).name, text))
    return texts


def licence_summary(dist: metadata.Distribution) -> str:
    md = dist.metadata
    summary = md.get("License-Expression") or (md.get("License") or "").strip().splitlines()[:1]
    if isinstance(summary, list):
        summary = summary[0] if summary else ""
    classifiers = [c.split(" :: ")[-1] for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    summary = summary or ", ".join(classifiers) or "see the texts below"
    return summary if len(summary) <= 120 else summary[:117].rsplit(" ", 1)[0] + "..."


def distribution_component(dist: metadata.Distribution) -> Component:
    name = dist.metadata["Name"]
    texts = licence_texts(dist)
    if not texts:
        raise MissingLicence(f"the bundled distribution {name} {dist.version} has no licence file")
    wheel = [line.split(": ", 1)[1] for line in (dist.read_text("WHEEL") or "").splitlines() if line.startswith("Tag:")]
    source = f"https://pypi.org/project/{name}/{dist.version}/" + (f" (wheel {', '.join(wheel)})" if wheel else "")
    return Component(name, dist.version, licence_summary(dist), source, texts)


# --- Python --------------------------------------------------------------------------------------------------


def python_licence() -> tuple[str, str]:
    for path in (Path(sysconfig.get_paths()["stdlib"]) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"):
        if path.is_file():
            return "LICENSE.txt of the Python installation", path.read_text(encoding="utf-8")
    raise MissingLicence("the build interpreter has no LICENSE.txt")


def _attr(module: str, name: str) -> Callable[[], str]:
    def read() -> str:
        value = getattr(importlib.import_module(module), name)
        return ".".join(str(v) for v in value[:3]) if isinstance(value, tuple) else str(value)

    return read


def incorporated_versions() -> list[str]:
    """The versions of the libraries CPython incorporates, as this interpreter reports them."""
    found = []
    for label, module, attr in (
        ("OpenSSL", "ssl", "OPENSSL_VERSION"),
        ("zlib", "zlib", "ZLIB_RUNTIME_VERSION"),
        ("expat", "pyexpat", "EXPAT_VERSION"),
        ("libmpdec", "_decimal", "__libmpdec_version__"),
    ):
        try:
            found.append(f"{label}: {_attr(module, attr)()}")
        except ImportError, AttributeError:
            continue
    return found


@dataclass(frozen=True)
class Linked:
    """A library a Python build links in that CPython's own licence list does not cover."""

    name: str
    modules: tuple[str, ...]  # present when one of these modules is built in or bundled as an extension
    licence: str
    texts: tuple[str, ...]
    source: str
    version: Callable[[], str] | None = None
    posix_only: bool = False  # on Windows the module uses a system library instead
    windows_only: bool = False  # elsewhere the module uses a library CPython's own licence list covers


LINKED = (
    Linked("bzip2", ("_bz2",), "bzip2-1.0.6", ("bzip2.txt",), "https://sourceware.org/bzip2/"),
    Linked("XZ Utils (liblzma)", ("_lzma",), "0BSD", ("xz.txt",), "https://tukaani.org/xz/"),
    Linked(  # since Python 3.14; tarfile, zipfile and shutil import it
        "Zstandard (libzstd)",
        ("_zstd",),
        "BSD-3-Clause and MIT (libdivsufsort-lite)",
        ("zstd.txt",),
        "https://github.com/facebook/zstd",
        _attr("_zstd", "zstd_version"),
    ),
    Linked(  # since Python 3.14 the zlib module of Windows builds is zlib-ng
        "zlib-ng",
        ("zlib",),
        "Zlib",
        ("zlib-ng.txt",),
        "https://github.com/zlib-ng/zlib-ng",
        _attr("zlib", "ZLIBNG_VERSION"),
        windows_only=True,
    ),
    Linked(
        "SQLite",
        ("_sqlite3",),
        "blessing (public domain)",
        ("sqlite.txt",),
        "https://sqlite.org/",
        _attr("sqlite3", "sqlite_version"),
    ),
    Linked(
        "HACL*",
        ("_md5", "_sha1", "_sha2", "_sha3", "_blake2", "_hmac"),
        "MIT",
        ("hacl.txt",),
        "https://github.com/hacl-star/hacl-star",
    ),
    Linked(
        "libuuid (util-linux)",
        ("_uuid",),
        "BSD-3-Clause",
        ("libuuid.txt",),
        "https://github.com/util-linux/util-linux",
        posix_only=True,
    ),
    Linked(
        "ncurses",
        ("_curses", "_curses_panel"),
        "X11-style (MIT)",
        ("ncurses.txt",),
        "https://invisible-island.net/ncurses/",
        _attr("_curses", "ncurses_version"),
    ),
    Linked(
        "libedit",
        ("readline",),
        "BSD-3-Clause",
        ("libedit.txt",),
        "https://thrysoee.dk/editline/",
        _attr("readline", "_READLINE_LIBRARY_VERSION"),
    ),
)


def linked_present(item: Linked, extensions: set[str], builtins: Iterable[str], windows: bool) -> bool:
    if (windows and item.posix_only) or (not windows and item.windows_only):
        return False
    return any(m in builtins or m in extensions for m in item.modules)


def python_components(extensions: set[str], builtins: Iterable[str], windows: bool) -> list[Component]:
    version = platform.python_version()
    python = Component(
        "Python",
        version,
        "PSF-2.0 (and the licences of the software it incorporates)",
        f"https://www.python.org/downloads/release/python-{version.replace('.', '')}/",
        [python_licence(), ("Software incorporated in CPython", text_of("cpython-incorporated.txt"))],
        {f"incorporated, as built: {v}" for v in incorporated_versions()},
    )
    components = [python]
    for item in LINKED:
        if linked_present(item, extensions, builtins, windows):
            try:
                version = item.version() if item.version else ""
            except ImportError, AttributeError:
                version = ""
            built = f"as built into Python {platform.python_version()}"
            if version and not re.search(r"\d", version):  # "EditLine wrapper": a name, not a version
                version = f"{built} ({version})"
            components.append(
                Component(
                    item.name,
                    version or built,
                    item.licence,
                    item.source,
                    [(t, text_of(t)) for t in item.texts],
                    {f"linked into Python ({', '.join(m for m in item.modules if m in extensions or m in builtins)})"},
                )
            )
    return components


# --- native libraries ----------------------------------------------------------------------------------------


def scan(path: Path, pattern: bytes) -> str:
    """The first group of `pattern` in a binary file, or ""."""
    m = re.search(pattern, path.read_bytes())
    return m.group(1).decode("ascii", "replace") if m else ""


def libusb_version(path: Path) -> str:
    class Version(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint16) for n in ("major", "minor", "micro", "nano")] + [
            ("rc", ctypes.c_char_p),
            ("describe", ctypes.c_char_p),
        ]

    lib = ctypes.CDLL(str(path))
    lib.libusb_get_version.restype = ctypes.POINTER(Version)
    v = lib.libusb_get_version().contents
    return f"{v.major}.{v.minor}.{v.micro}"


def string_version(function: str) -> Callable[[Path], str]:
    def read(path: Path) -> str:
        out = ctypes.c_char_p()
        getattr(ctypes.CDLL(str(path)), function)(ctypes.byref(out), *([None] if "blkid" in function else []))
        return (out.value or b"").decode()

    return read


def util_linux_version(path: Path) -> str:
    """libuuid reports no version: it is the util-linux of the libblkid next to it."""
    for sibling in sorted(path.parent.glob("libblkid*")):
        version = string_version("blkid_get_library_version")(sibling)
        if version:
            return f"{version} (util-linux, as libblkid next to it)"
    return ""


def system_package_version(path: Path) -> str:
    """The version of the system package a library collected from the build system belongs to (dpkg), or ""."""
    if not shutil.which("dpkg"):
        return ""
    owner = subprocess.run(["dpkg", "-S", str(path)], capture_output=True, text=True)
    package = owner.stdout.split(":", 1)[0].strip() if owner.returncode == 0 else ""
    if not package:
        return ""
    version = subprocess.run(["dpkg-query", "-W", "-f", "${Version}", package], capture_output=True, text=True)
    return f"{package} {version.stdout.strip()}" if version.returncode == 0 and version.stdout.strip() else ""


def pcre2_version(path: Path) -> str:
    buf = ctypes.create_string_buffer(64)
    ctypes.CDLL(str(path)).pcre2_config_8(11, buf)  # PCRE2_CONFIG_VERSION
    return buf.value.decode().split()[0]


# Where the exact source packages of each Enterprise Linux major version are, by that version. AlmaLinux 8.10 is the
# last AlmaLinux 8 release; its vault lists the older builds as well (a first release "-4.el8", an "el8_6" update)
# and signs its metadata with the current AlmaLinux 8 key (the vaults of 8.0 to 8.8 use the key that expired in 2024).
EL_SOURCES = {"8": "https://vault.almalinux.org/8.10/BaseOS/Source/"}


def el_package(path: Path) -> tuple[str, str, str] | None:
    """(version, release, Enterprise Linux major version) of an Enterprise Linux build, from its debug link.

    The release is "82.el8_10.20" for an update or "4.el8" for a package unchanged since the first release."""
    m = re.search(rb"\.so[\d.]*-(\d[\w.+]*)-(\d+\.el(\d+)(?:_\d+)?(?:\.\d+)*)\.\w+\.debug", path.read_bytes())
    return (m[1].decode(), m[2].decode(), m[3].decode()) if m else None


def pe_version(path: Path) -> str:
    """The file version of a Windows PE file (its VS_FIXEDFILEINFO), or ""."""
    data = path.read_bytes()
    at = data.find(b"\xbd\x04\xef\xfe")
    if at < 0 or len(data) < at + 16:
        return ""
    ms, ls = int.from_bytes(data[at + 8 : at + 12], "little"), int.from_bytes(data[at + 12 : at + 16], "little")
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


@dataclass(frozen=True)
class Native:
    prefix: str  # the file name starts with this
    name: str
    licence: str
    texts: tuple[str, ...]
    version: Callable[[Path], str]
    source: Callable[[str], str]  # where the sources are (upstream), given the version
    srpm: str = ""  # the Enterprise Linux source package the build comes from (from its debug link)


def util_linux_source(version: str) -> str:
    release = ".".join(version.split(".")[:2])
    return f"https://mirrors.edge.kernel.org/pub/linux/utils/util-linux/v{release}/"


def system_package_source(path: Path) -> str:
    """The build system's package (and its source package) a collected library belongs to, from dpkg, or ""."""
    if not shutil.which("dpkg"):
        return ""
    fields = "${source:Package} ${source:Version}"
    owner = subprocess.run(["dpkg", "-S", str(path)], capture_output=True, text=True)
    package = owner.stdout.split(":", 1)[0].strip() if owner.returncode == 0 else ""
    if not package:
        return ""
    found = subprocess.run(["dpkg-query", "-W", "-f", fields, package], capture_output=True, text=True)
    if found.returncode != 0 or not found.stdout.strip():
        return ""
    src, version = found.stdout.split()
    return f"the build system's source package {src} {version}"


NATIVE = (
    # Linux: the libraries the hidapi wheel vendors (auditwheel, from the manylinux_2_28 image: AlmaLinux 8 builds)
    Native(
        "libusb-1",
        "libusb",
        "LGPL-2.1-or-later",
        ("libusb-authors.txt", "lgpl-2.1.txt"),
        libusb_version,
        lambda v: f"https://github.com/libusb/libusb/releases/tag/v{v}",
        "libusbx",
    ),
    Native(
        "libudev",
        "libudev (systemd)",
        "LGPL-2.1-or-later",
        ("systemd-copyright.txt", "lgpl-2.1.txt"),
        lambda p: scan(p, rb"systemd[ -]?(\d{3})"),
        lambda v: f"https://github.com/systemd/systemd/releases/tag/v{v}",
        "systemd",
    ),
    Native(
        "libblkid",
        "libblkid (util-linux)",
        "LGPL-2.1-or-later",
        ("util-linux-lgpl.txt", "lgpl-2.1.txt"),
        string_version("blkid_get_library_version"),
        util_linux_source,
        "util-linux",
    ),
    Native(
        "libmount",
        "libmount (util-linux)",
        "LGPL-2.1-or-later",
        ("util-linux-lgpl.txt", "lgpl-2.1.txt"),
        string_version("mnt_get_library_version"),
        util_linux_source,
        "util-linux",
    ),
    Native(
        "libuuid",
        "libuuid (util-linux)",
        "BSD-3-Clause",
        ("libuuid.txt",),
        util_linux_version,
        lambda v: "https://github.com/util-linux/util-linux",
        "util-linux",
    ),
    Native(
        "libselinux",
        "libselinux",
        "public domain",
        ("libselinux.txt",),
        lambda p: "",
        lambda v: "https://github.com/SELinuxProject/selinux",
        "libselinux",
    ),
    Native(
        "libpcre2-8",
        "PCRE2",
        "BSD-3-Clause WITH PCRE2-exception",
        ("pcre2.txt",),
        pcre2_version,
        lambda v: f"https://github.com/PCRE2Project/pcre2/releases/tag/pcre2-{v}",
        "pcre2",
    ),
    # Linux: the GCC run-time library PyInstaller collects from the build system
    Native(
        "libgcc_s",
        "libgcc (GCC run-time library)",
        "GPL-3.0-or-later WITH GCC-exception-3.1",
        ("libgcc-copyright.txt", "gpl-3.0.txt", "gcc-runtime-exception.txt"),
        lambda p: system_package_version(Path(os.path.realpath(p))) or scan(p, rb"GCC: \(([^)]*)\)"),
        lambda v: "https://gcc.gnu.org/",
    ),
    # Windows: the Visual C++ run-time, when PyInstaller takes it from elsewhere than the Python installation
    Native(
        "vcruntime140",
        "Microsoft Visual C++ run-time",
        "Microsoft Distributable Code (Visual C++ Redistributable)",
        ("msvc-runtime.txt",),
        pe_version,
        lambda v: "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist",
    ),
)
# The Universal C run-time ships with Windows 10 and later: the specs leave its forwarders out of the binaries.
UCRT = re.compile(r"^(api-ms-win-.*|ucrtbase)\.dll$", re.IGNORECASE)


def native_component(path: Path) -> Component:
    if UCRT.match(path.name):
        raise MissingLicence(
            f"{path}: the Universal C run-time ships with Windows 10 and later; leave it out of the build "
            "(main.spec and cli.spec drop api-ms-win-*.dll and ucrtbase.dll)"
        )
    for lib in NATIVE:
        if path.name.lower().startswith(lib.prefix.lower()):
            try:
                version = lib.version(path)
            except OSError, AttributeError:
                version = ""
            el = el_package(path) if lib.srpm else None
            if lib.srpm and (el is None or el[2] not in EL_SOURCES):
                # fail closed: a release must not go out without the exact source of an Enterprise Linux build
                what = "names no Enterprise Linux build" if el is None else f"names an el{el[2]} build"
                raise MissingLicence(
                    f"{path}: {lib.name} comes from an Enterprise Linux package ({lib.srpm}), but its debug link "
                    f"{what} whose exact source package this release could attach"
                )
            source = lib.source(version or (el[0] if el else ""))
            package = None
            if el is not None:
                srpm = f"{lib.srpm}-{el[0]}-{el[1]}.src.rpm"
                repository = EL_SOURCES[el[2]]
                package = {"name": lib.srpm, "version": el[0], "release": el[1], "file": srpm, "repository": repository}
                version = f"{version or el[0]} (AlmaLinux {el[2]} build {lib.srpm}-{el[0]}-{el[1]})"
                source += f"; the exact source of this build: {repository}Packages/{srpm} (attached to the release)"
            elif lib.prefix == "libgcc_s":
                source += f"; {system_package_source(Path(os.path.realpath(path))) or 'the build system GCC'}"
            return Component(
                lib.name,
                version or "not recorded in the library",
                lib.licence,
                source,
                [(t, text_of(t)) for t in lib.texts],
                set(),
                package,
            )
    raise MissingLicence(f"{path}: a bundled native library without a licence text in packaging/licenses")


# --- the Python installation -------------------------------------------------------------------------------------

# Standard extension modules that link code none of the texts here covers, or that are not part of a release build.
DENIED_EXTENSIONS = frozenset(
    {"_tkinter", "_dbm", "_gdbm", "_crypt", "nis", "_ctypes_test", "_xxtestfuzz", "xxsubtype", "xxlimited"}
)


def readline_is_libedit() -> bool:
    """Whether this interpreter's readline module is built on libedit (BSD), not GNU readline (GPL)."""
    try:
        return "editline" in importlib.import_module("readline")._READLINE_LIBRARY_VERSION.lower()
    except ImportError, AttributeError:
        return False


# Libraries of the Python installation, by file name, and the module whose licence entry (LINKED) they need ("" for
# the interpreter itself, the Visual C++ run-time whose terms are in the Windows build's LICENSE.txt, and CPython's
# incorporated software: OpenSSL, libffi, expat, zlib, libmpdec).
PYTHON_LIBRARIES = tuple(
    (re.compile(pattern), module)
    for pattern, module in (
        (r"python3\d*\.dll", ""),
        (r"Python", ""),  # the python.org framework build's library (Python.framework/Versions/3.x/Python)
        (r"libpython3(\.\d+)?\.(so(\.[\d.]+)?|dylib)", ""),
        (r"(?i:vcruntime140(_1)?\.dll)", ""),
        (r"(?i:lib(crypto|ssl)-3[\w-]*\.dll)", ""),
        (r"lib(crypto|ssl)\.(3\.dylib|so\.3)", ""),
        (r"(?i:libffi-\d+\.dll)|libffi(\.\d+)*\.(dylib|so(\.[\d.]+)?)", ""),
        (r"libexpat(\.\d+)*\.(dylib|so(\.[\d.]+)?)", ""),
        (r"libz(\.\d+)*\.(dylib|so(\.[\d.]+)?)", ""),
        (r"libmpdec(\.\d+)*\.(dylib|so(\.[\d.]+)?)", ""),
        (r"(?i:sqlite3\.dll)|libsqlite3(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "_sqlite3"),
        (r"liblzma(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "_lzma"),
        (r"libbz2(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "_bz2"),
        (r"lib(ncurses|panel|form|menu)w?(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "_curses"),
        (r"libedit(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "readline"),
        (r"libuuid(\.\d+)*\.(dylib|so(\.[\d.]+)?)", "_uuid"),
    )
)
# The framework build's bundle description (case-insensitive: Windows folds the case of paths).
INFO_PLIST = re.compile(r"(^|[\\/])Resources[\\/]Info\.plist$", re.IGNORECASE)


def python_part(
    file: str, kind: str, path: str, stdlib: str, libedit: bool | None = None
) -> tuple[str | None, str | None]:
    """(why a file of the Python installation is not covered by the texts here or None, the LINKED module it needs)."""
    if kind in ("PYMODULE", "PYSOURCE"):
        return None, None
    if kind == "DATA":
        if within(path, stdlib) and not re.search(r"(^|[\\/])(tcl|tk|tkinter|idlelib)", path[len(stdlib) :]):
            return None, None
        if INFO_PLIST.search(path):
            return None, None
        return "a data file of the Python installation", None
    if kind == "EXTENSION":
        module = file.split(".")[0]
        if module in DENIED_EXTENSIONS or module.startswith(("_test", "xxlimited")):
            return (
                f"Python's {module} extension links code no licence text here covers (exclude it from the build)",
                None,
            )
        if module not in sys.stdlib_module_names:
            return f"{module} is not a standard extension module of this Python (exclude it from the build)", None
        if module == "readline" and not (readline_is_libedit() if libedit is None else libedit):
            return "Python's readline extension is built on GNU readline (GPL): exclude it from the build", None
        return None, module
    for pattern, module in PYTHON_LIBRARIES:
        if pattern.fullmatch(file):
            return None, module or None
    return "a library of the Python installation (exclude it from the build)", None


# --- putting it together -------------------------------------------------------------------------------------


def within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def collect(
    build_dirs: Iterable[Path], windows: bool | None = None, builtins: Iterable[str] | None = None
) -> list[Component]:
    """Every component the builds bundle. Raises MissingLicence listing everything that has no licence text."""
    build_dirs = list(build_dirs)
    windows = sys.platform == "win32" if windows is None else windows
    entries = toc_entries(build_dirs)
    owner, dirs = owners(), package_dirs()
    base, stdlib = norm(sys.base_prefix), norm(sysconfig.get_paths()["stdlib"])
    own = [norm(ROOT / "src"), norm(ROOT / "main.py"), norm(ROOT / "cli.py")] + [norm(b) for b in build_dirs]
    by_dist: dict[str, Component] = {}
    natives: dict[str, Component] = {}
    extensions: set[str] = set()
    missing: list[str] = []
    for name, source, kind in entries:
        path = norm(source)
        file = name.replace("\\", "/").rsplit("/", 1)[-1]
        dist = owner_of(path, kind, owner, dirs)
        if dist is not None and not (is_vendored(Path(path)) and dist.metadata["Name"].lower() not in VENDORED_COVERED):
            key = dist.metadata["Name"].lower()
            try:
                if key not in by_dist:
                    by_dist[key] = distribution_component(dist)
                by_dist[key].bundled.add(name)
            except MissingLicence as e:
                missing.append(str(e))
        elif dist is None and within(path, base):
            problem, module = python_part(file, kind, path, stdlib)
            if problem:
                missing.append(f"{source}: {problem}")
            elif module:
                extensions.add(module)
        elif dist is None and any(within(path, o) for o in own):
            continue  # this project's own code (LICENSE) and PyInstaller's build products
        elif kind != "BINARY" and kind != "EXTENSION":
            missing.append(f"{source}: a bundled file that no installed distribution owns")
        else:
            try:
                component = native_component(Path(source))
            except MissingLicence as e:
                missing.append(str(e))
            else:
                natives.setdefault(component.name, component).bundled.add(name)
    if missing:
        raise MissingLicence("\n".join(dict.fromkeys(missing)))
    pyinstaller = metadata.distribution("pyinstaller")
    bootloader = distribution_component(pyinstaller)
    bootloader.name, bootloader.bundled = "PyInstaller bootloader and run-time", {"the executable's bootloader"}
    by_dist.pop("pyinstaller", None)
    builtins = sys.builtin_module_names if builtins is None else builtins
    return (
        python_components(extensions, builtins, windows)
        + [bootloader]
        + [by_dist[k] for k in sorted(by_dist)]
        + [natives[k] for k in sorted(natives)]
    )


def render(components: list[Component], platform_name: str, project: str, version: str) -> str:
    lines = [
        f"Third-party licences of the {project} {version} binaries for {platform_name}",
        "",
        "These binaries were built with PyInstaller and contain the following software, unmodified. For each: its",
        "name, exact version, licence, where it comes from, and the full licence texts. This project's own licence",
        "is LICENSE; THIRD_PARTY_NOTICES.md explains the list. The Source line of each library says where its",
        "sources are; for a library that records its build (the Linux libraries vendored by the hidapi wheel are",
        "AlmaLinux 8 builds), it names the exact source package of the bundled build, and that source package",
        "(.src.rpm) is attached to the same GitHub release as these binaries. The libraries are not modified, and",
        "you may rebuild the binaries with other versions of them from this project's sources (docs/development.md).",
        "",
        "Contents:",
    ]
    lines += [f"  - {c.name} {c.version} ({c.licence})" for c in components]
    seen: dict[str, str] = {}
    for c in components:
        lines += ["", RULE, f"{c.name} {c.version}", f"Licence: {c.licence}", f"Source: {c.source}"]
        if c.bundled:
            shown = sorted(c.bundled)
            lines.append("Bundled: " + ", ".join(shown[:8]) + (f" and {len(shown) - 8} more" if len(shown) > 8 else ""))
        for title, text in c.texts:
            digest = hashlib.sha256(text.strip().encode()).hexdigest()
            lines += ["", f"--- {title} ---", ""]
            if digest in seen:
                lines.append(f"(the same text as given for {seen[digest]} above)")
            else:
                seen[digest] = f"{c.name} ({title})"
                lines.append(text.rstrip())
    return "\n".join(lines) + "\n"


def source_packages(components: list[Component]) -> list[dict[str, str]]:
    """The exact source packages of the bundled builds that record one, once each, with the components they serve."""
    packages: dict[str, dict] = {}
    for c in components:
        if c.package:
            entry = packages.setdefault(c.package["file"], {**c.package, "components": []})
            entry["components"].append(c.name)
    return [packages[k] for k in sorted(packages)]


def project_info(root: Path = ROOT) -> tuple[str, str]:
    """The project's name (the README's title) and version (pyproject.toml)."""
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    title = (root / "README.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
    return title or project["name"], project["version"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", type=Path, action="append", required=True, help="a PyInstaller build folder")
    ap.add_argument("--platform", required=True, help="e.g. windows-x86_64, macos-arm64, linux-x86_64")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sources", type=Path, help="also write the exact source packages to attach (JSON)")
    args = ap.parse_args(argv)
    try:
        components = collect(args.build)
    except MissingLicence as e:
        for line in str(e).splitlines():
            print(f"licences: {line}", file=sys.stderr)
        return 1
    name, version = project_info()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(components, args.platform, name, version), encoding="utf-8")
    print(f"wrote {args.out}: {len(components)} components")
    if args.sources:
        packages = source_packages(components)
        args.sources.parent.mkdir(parents=True, exist_ok=True)
        args.sources.write_text(json.dumps(packages, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.sources}: {len(packages)} source packages to attach")
    return 0


if __name__ == "__main__":
    sys.exit(main())

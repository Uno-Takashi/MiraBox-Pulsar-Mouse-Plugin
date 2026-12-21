"""Write THIRD_PARTY_LICENSES.txt: the full licence texts of everything a PyInstaller build bundles.

    uv run python scripts/licenses.py --platform windows-x86_64 --build build/main --build build/cli \\
        --out dist/THIRD_PARTY_LICENSES-windows-x86_64.txt

Run it with the interpreter that built the binaries, after PyInstaller. What the binaries contain comes from
PyInstaller's tables of contents (`PYZ-00.toc`, `PKG-00.toc` in each build folder), and every file there is traced
to where it came from:

- the Python installation: Python's own LICENSE.txt (from the build interpreter), CPython's licences for the software
  it incorporates (packaging/licenses/cpython-incorporated.txt: OpenSSL, expat, libffi, zlib, libmpdec, ...), and the
  libraries this Python build links in that CPython does not list (bzip2, XZ, SQLite, HACL*, libuuid, ncurses,
  libedit; from packaging/licenses, versions from the interpreter where it reports them);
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
        except (ImportError, AttributeError):
            continue
    return found


@dataclass(frozen=True)
class Linked:
    """A library a Python build links in that CPython's own licence list does not cover."""

    name: str
    module: str  # present when this module is built in or bundled as an extension
    licence: str
    texts: tuple[str, ...]
    source: str
    version: Callable[[], str] | None = None
    posix_only: bool = False  # on Windows the module uses a system library instead


LINKED = (
    Linked("bzip2", "_bz2", "bzip2-1.0.6", ("bzip2.txt",), "https://sourceware.org/bzip2/"),
    Linked("XZ Utils (liblzma)", "_lzma", "0BSD", ("xz.txt",), "https://tukaani.org/xz/"),
    Linked(
        "SQLite",
        "_sqlite3",
        "blessing (public domain)",
        ("sqlite.txt",),
        "https://sqlite.org/",
        _attr("sqlite3", "sqlite_version"),
    ),
    Linked("HACL*", "_sha2", "MIT", ("hacl.txt",), "https://github.com/hacl-star/hacl-star"),
    Linked(
        "libuuid (util-linux)",
        "_uuid",
        "BSD-3-Clause",
        ("libuuid.txt",),
        "https://github.com/util-linux/util-linux",
        posix_only=True,
    ),
    Linked(
        "ncurses",
        "_curses",
        "X11-style (MIT)",
        ("ncurses.txt",),
        "https://invisible-island.net/ncurses/",
        _attr("_curses", "ncurses_version"),
    ),
    Linked(
        "libedit",
        "readline",
        "BSD-3-Clause",
        ("libedit.txt",),
        "https://thrysoee.dk/editline/",
        _attr("readline", "_READLINE_LIBRARY_VERSION"),
    ),
)


def linked_present(item: Linked, extensions: set[str], builtins: Iterable[str], windows: bool) -> bool:
    if item.posix_only and windows:
        return False
    return item.module in builtins or item.module in extensions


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
            except (ImportError, AttributeError):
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
                    {f"linked into Python ({item.module})"},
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


@dataclass(frozen=True)
class Native:
    prefix: str  # the file name starts with this
    name: str
    licence: str
    texts: tuple[str, ...]
    version: Callable[[Path], str]
    source: Callable[[str], str]


EL8 = (
    "the AlmaLinux 8 source package of the manylinux_2_28 image the wheel was built in (https://vault.almalinux.org/8/)"
)


def util_linux_source(version: str) -> str:
    release = ".".join(version.split(".")[:2])
    return f"https://mirrors.edge.kernel.org/pub/linux/utils/util-linux/v{release}/; as built: {EL8}"


NATIVE = (
    Native(
        "libusb-1",
        "libusb",
        "LGPL-2.1-or-later",
        ("libusb-authors.txt", "lgpl-2.1.txt"),
        libusb_version,
        lambda v: f"https://github.com/libusb/libusb/releases/tag/v{v}",
    ),
    Native(
        "libudev",
        "libudev (systemd)",
        "LGPL-2.1-or-later",
        ("lgpl-2.1.txt",),
        lambda p: scan(p, rb"systemd[ -]?(\d{3})"),
        lambda v: f"https://github.com/systemd/systemd/releases/tag/v{v}; as built: {EL8}",
    ),
    Native(
        "libblkid",
        "libblkid (util-linux)",
        "LGPL-2.1-or-later",
        ("util-linux-lgpl.txt", "lgpl-2.1.txt"),
        string_version("blkid_get_library_version"),
        util_linux_source,
    ),
    Native(
        "libmount",
        "libmount (util-linux)",
        "LGPL-2.1-or-later",
        ("util-linux-lgpl.txt", "lgpl-2.1.txt"),
        string_version("mnt_get_library_version"),
        util_linux_source,
    ),
    Native(
        "libuuid",
        "libuuid (util-linux)",
        "BSD-3-Clause",
        ("libuuid.txt",),
        util_linux_version,
        lambda v: f"https://github.com/util-linux/util-linux; as built: {EL8}",
    ),
    Native(
        "libselinux",
        "libselinux",
        "public domain",
        ("libselinux.txt",),
        lambda p: scan(p, rb"libselinux\.so\.1-(\d[\w.]*?-\d+\.el\d+(?:_\d+)?)"),
        lambda v: f"https://github.com/SELinuxProject/selinux; as built: {EL8}",
    ),
    Native(
        "libpcre2-8",
        "PCRE2",
        "BSD-3-Clause WITH PCRE2-exception",
        ("pcre2.txt",),
        pcre2_version,
        lambda v: f"https://github.com/PCRE2Project/pcre2/releases/tag/pcre2-{v}; as built: {EL8}",
    ),
    Native(
        "libgcc_s",
        "libgcc (GCC run-time library)",
        "GPL-3.0-or-later WITH GCC-exception-3.1",
        ("gpl-3.0.txt", "gcc-runtime-exception.txt"),
        lambda p: system_package_version(Path(os.path.realpath(p))) or scan(p, rb"GCC: \(([^)]*)\)"),
        lambda v: f"https://gcc.gnu.org/ (the build system's GCC run-time library, collected by PyInstaller: {v})",
    ),
)


def native_component(path: Path) -> Component:
    for lib in NATIVE:
        if path.name.lower().startswith(lib.prefix.lower()):
            try:
                version = lib.version(path)
            except (OSError, AttributeError):
                version = ""
            version = version or "not recorded in the library"
            return Component(
                lib.name, version, lib.licence, lib.source(version), [(t, text_of(t)) for t in lib.texts], set()
            )
    raise MissingLicence(f"{path}: a bundled native library without a licence text in packaging/licenses")


# --- putting it together -------------------------------------------------------------------------------------


def collect(build_dirs: Iterable[Path], windows: bool | None = None) -> list[Component]:
    windows = sys.platform == "win32" if windows is None else windows
    entries = toc_entries(build_dirs)
    owner = owners()
    base = norm(sys.base_prefix)
    root = norm(ROOT)
    by_dist: dict[str, Component] = {}
    natives: dict[str, Component] = {}
    extensions: set[str] = set()
    for name, source, kind in entries:
        path = norm(source)
        module = re.split(r"[./\\]", Path(name).name)[0]
        dist = owner.get(path)
        if dist is not None and not (is_vendored(Path(path)) and dist.metadata["Name"].lower() not in VENDORED_COVERED):
            key = dist.metadata["Name"].lower()
            if key not in by_dist:
                by_dist[key] = distribution_component(dist)
            by_dist[key].bundled.add(name)
        elif dist is None and path.startswith(base + os.sep):
            if kind == "EXTENSION":
                extensions.add(module)
        elif dist is None and path.startswith(root + os.sep):
            continue  # this project's own code (LICENSE) and PyInstaller's build products
        else:
            component = native_component(Path(source))
            natives.setdefault(component.name, component).bundled.add(name)
    pyinstaller = metadata.distribution("pyinstaller")
    bootloader = distribution_component(pyinstaller)
    bootloader.name, bootloader.bundled = "PyInstaller bootloader and run-time", {"the executable's bootloader"}
    by_dist.pop("pyinstaller", None)
    return (
        python_components(extensions, sys.builtin_module_names, windows)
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
        "is LICENSE; THIRD_PARTY_NOTICES.md explains the list. For the libraries under the LGPL, the Source line",
        "says where the sources of exactly the versions bundled can be obtained; they are not modified, and you may",
        "rebuild the binaries with other versions of them from this project's sources (docs/development.md).",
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
    args = ap.parse_args(argv)
    try:
        components = collect(args.build)
    except MissingLicence as e:
        print(f"licences: {e}", file=sys.stderr)
        return 1
    name, version = project_info()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(components, args.platform, name, version), encoding="utf-8")
    print(f"wrote {args.out}: {len(components)} components")
    return 0


if __name__ == "__main__":
    sys.exit(main())

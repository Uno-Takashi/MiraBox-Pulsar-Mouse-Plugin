"""Download and verify the exact source packages that every release attaches.

    uv run --no-project python scripts/sources.py --list dist/SOURCES-linux-x86_64.json --out dist

scripts/licenses.py lists them (`--sources`): the AlmaLinux 8 source RPMs of the libraries the hidapi wheel vendors
into the Linux command line (libusb, libudev, libblkid, libmount under the LGPL; libuuid, libselinux, PCRE2 with
them), read from the libraries' own debug links, so the list follows the build and never drifts. For each package:

1. the repository's repodata/repomd.xml is downloaded and its signature (repomd.xml.asc) verified with gpg against
   AlmaLinux 8's key, whose fingerprint is pinned here;
2. the primary metadata it names is downloaded and checked against repomd's sha256, and the package's entry found
   (name, version, release, arch "src") with its sha256;
3. the source RPM is downloaded over HTTPS, its sha256 compared with that entry, and its header's name, version and
   release compared with what licenses.py read from the libraries.

Fails (exit 1) when any package is missing or does not match; nothing is written then but what was verified.
libgcc_s (GPL-3.0 with the GCC Runtime Library Exception) is not in the list: the exception allows distributing it
with the program without the GPL's source obligations.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

KEY_URL = "https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-8"
KEY_FINGERPRINT = "BC5EDDCADF502C077F1582882AE81E8ACED7258B"  # AlmaLinux OS 8 <packager@almalinux.org> (2023 key)
REPO = "{http://linux.duke.edu/metadata/repo}"
COMMON = "{http://linux.duke.edu/metadata/common}"
TAG_NAME, TAG_VERSION, TAG_RELEASE = 1000, 1001, 1002


class SourceError(Exception):
    """A source package that is missing or does not match."""


Fetch = Callable[[str], bytes]


def fetch(url: str) -> bytes:
    """GET `url` (HTTPS); SourceError unless it answers 200."""
    request = urllib.request.Request(url, headers={"User-Agent": "release-sources/1"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            status = getattr(response, "status", None)  # None for file: URLs
            if status not in (None, 200):
                raise SourceError(f"{url}: HTTP {status}")
            return response.read()
    except OSError as e:
        raise SourceError(f"{url}: {e}") from e


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_signature(repomd: bytes, signature: bytes, key: bytes, gpg: str | None = None) -> None:
    """Check repomd.xml's detached signature against the pinned AlmaLinux 8 key (gpg in a throw-away home)."""
    gpg = gpg or shutil.which("gpg")
    if not gpg:
        raise SourceError("gpg is needed to verify the repository's signature")
    with tempfile.TemporaryDirectory() as home:
        os.chmod(home, 0o700)
        files = {name: Path(home, name) for name in ("key.asc", "repomd.xml", "repomd.xml.asc")}
        for (_, path), data in zip(files.items(), (key, repomd, signature), strict=True):
            path.write_bytes(data)
        env = {**os.environ, "GNUPGHOME": home}
        subprocess.run([gpg, "--batch", "--quiet", "--import", str(files["key.asc"])], env=env, capture_output=True)
        result = subprocess.run(
            [gpg, "--batch", "--status-fd", "1", "--verify", str(files["repomd.xml.asc"]), str(files["repomd.xml"])],
            env=env,
            capture_output=True,
            text=True,
        )
    valid = [line.split() for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    if result.returncode != 0 or not valid or valid[0][-1].upper() != KEY_FINGERPRINT:
        raise SourceError("repomd.xml is not signed by AlmaLinux 8's key")


def primary_entries(repository: str, get: Fetch, key: bytes, check: Callable = verify_signature) -> dict:
    """{(name, version, release): (sha256, location)} of the source packages in a signed repository."""
    repomd = get(repository + "repodata/repomd.xml")
    check(repomd, get(repository + "repodata/repomd.xml.asc"), key)
    data = next((d for d in ET.fromstring(repomd).iter(REPO + "data") if d.get("type") == "primary"), None)
    if data is None:
        raise SourceError(f"{repository}: repomd.xml names no primary metadata")
    location = data.find(REPO + "location").get("href")
    compressed = get(repository + location)
    if sha256(compressed) != data.find(REPO + "checksum").text.strip():
        raise SourceError(f"{repository}{location}: checksum does not match repomd.xml")
    entries = {}
    for package in ET.fromstring(gzip.decompress(compressed)).iter(COMMON + "package"):
        if package.findtext(COMMON + "arch") != "src":
            continue
        version = package.find(COMMON + "version")
        checksum = package.find(COMMON + "checksum")
        if checksum is None or checksum.get("type") != "sha256":
            continue
        key_ = (package.findtext(COMMON + "name"), version.get("ver"), version.get("rel"))
        entries[key_] = (checksum.text.strip(), package.find(COMMON + "location").get("href"))
    return entries


def rpm_tags(data: bytes) -> dict[int, str]:
    """The string tags of an RPM's main header (name, version, release, ...)."""
    if data[:4] != b"\xed\xab\xee\xdb":
        raise SourceError("not an RPM file")

    def header(at: int) -> tuple[int, int, int]:
        if data[at : at + 3] != b"\x8e\xad\xe8":
            raise SourceError("broken RPM header")
        count, size = struct.unpack(">II", data[at + 8 : at + 16])
        return count, at + 16, at + 16 + 16 * count + size

    _, _, end = header(96)  # the signature header, after the 96-byte lead, padded to 8 bytes
    count, index, _ = header(end + (-end % 8))
    store = index + 16 * count
    tags = {}
    for i in range(count):
        tag, kind, offset, _ = struct.unpack(">iiii", data[index + 16 * i : index + 16 * i + 16])
        if kind == 6:  # a string
            tags[tag] = data[store + offset : data.index(b"\0", store + offset)].decode()
    return tags


def collect(packages: list[dict], out: Path, get: Fetch | None = None, check: Callable | None = None) -> list[Path]:
    """Download, verify and write every package into `out`. Raises SourceError listing every problem."""
    get, check = get or fetch, check or verify_signature
    key = get(KEY_URL) if packages else b""
    problems: list[str] = []
    written: list[Path] = []
    repositories: dict[str, dict] = {}
    for p in packages:
        name, version, release, file = p["name"], p["version"], p["release"], p["file"]
        try:
            if p["repository"] not in repositories:
                repositories[p["repository"]] = primary_entries(p["repository"], get, key, check)
            entry = repositories[p["repository"]].get((name, version, release))
            if entry is None:
                raise SourceError(f"{file}: not in {p['repository']}")
            digest, location = entry
            if Path(location).name != file:
                raise SourceError(f"{file}: the repository names it {Path(location).name}")
            data = get(p["repository"] + location)
            if sha256(data) != digest:
                raise SourceError(f"{file}: sha256 does not match the repository's metadata")
            tags = rpm_tags(data)
            found = (tags.get(TAG_NAME), tags.get(TAG_VERSION), tags.get(TAG_RELEASE))
            if found != (name, version, release):
                raise SourceError(f"{file}: the RPM says {found}, the build {(name, version, release)}")
        except SourceError as e:
            problems.append(str(e))
            continue
        out.mkdir(parents=True, exist_ok=True)
        (out / file).write_bytes(data)
        written.append(out / file)
    if problems:
        raise SourceError("\n".join(problems))
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", type=Path, action="append", required=True, help="a file licenses.py --sources wrote")
    ap.add_argument("--out", type=Path, required=True, help="where the verified source packages go")
    args = ap.parse_args(argv)
    packages = [p for f in args.list for p in json.loads(f.read_text(encoding="utf-8"))]
    try:
        written = collect(packages, args.out)
    except SourceError as e:
        for line in str(e).splitlines():
            print(f"sources: {line}", file=sys.stderr)
        return 1
    for path in written:
        print(f"verified {path.name} ({path.stat().st_size // 1024} KiB)")
    print(f"{len(written)} source packages verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The release's source packages (scripts/sources.py): download, signature, checksums, RPM headers."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sources", ROOT / "scripts" / "sources.py")
sources = importlib.util.module_from_spec(spec)
sys.modules["sources"] = sources
spec.loader.exec_module(sources)

REPO = "https://vault.example/8.10/BaseOS/Source/"


def rpm(name: str, version: str, release: str) -> bytes:
    """A minimal RPM: the lead, a signature header (padded to 8 bytes), the main header, a payload."""

    def header(tags):
        index, store = b"", b""
        for tag, value in tags:
            index += struct.pack(">iiii", tag, 6, len(store), 1)
            store += value.encode() + b"\0"
        return b"\x8e\xad\xe8\x01\0\0\0\0" + struct.pack(">II", len(tags), len(store)) + index + store

    signature = header([(1000, "sig")])
    pad = b"\0" * (-(96 + len(signature)) % 8)
    return b"\xed\xab\xee\xdb" + b"\0" * 92 + signature + pad + header([(1000, name), (1001, version), (1002, release)])


def package(name="systemd", version="239", release="82.el8_10.20"):
    return {
        "name": name,
        "version": version,
        "release": release,
        "file": f"{name}-{version}-{release}.src.rpm",
        "repository": REPO,
        "components": [name],
    }


def repository(*rpms: tuple[str, str, str, bytes], primary_checksum: str | None = None) -> dict[str, bytes]:
    """A signed repository's files by URL: repomd.xml, its signature, primary.xml.gz and the packages."""
    entries = ""
    files = {}
    for name, version, release, data in rpms:
        file = f"Packages/{name}-{version}-{release}.src.rpm"
        files[REPO + file] = data
        entries += (
            f'<package type="rpm"><name>{name}</name><arch>src</arch>'
            f'<version epoch="0" ver="{version}" rel="{release}"/>'
            f'<checksum type="sha256" pkgid="YES">{hashlib.sha256(data).hexdigest()}</checksum>'
            f'<location href="{file}"/></package>'
            f'<package type="rpm"><name>{name}</name><arch>x86_64</arch><version ver="{version}" rel="{release}"/>'
            f'<checksum type="sha256">0</checksum><location href="x.rpm"/></package>'
        )
    primary = gzip.compress(
        f'<metadata xmlns="http://linux.duke.edu/metadata/common" packages="1">{entries}</metadata>'.encode()
    )
    digest = primary_checksum or hashlib.sha256(primary).hexdigest()
    repomd = (
        '<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="other"><location href="o"/></data>'
        f'<data type="primary"><checksum type="sha256">{digest}</checksum>'
        '<location href="repodata/abc-primary.xml.gz"/></data></repomd>'
    ).encode()
    return {
        **files,
        REPO + "repodata/repomd.xml": repomd,
        REPO + "repodata/repomd.xml.asc": b"signature",
        REPO + "repodata/abc-primary.xml.gz": primary,
        sources.KEY_URL: b"key",
    }


def getter(files: dict[str, bytes]):
    asked = []

    def get(url: str) -> bytes:
        asked.append(url)
        if url not in files:
            raise sources.SourceError(f"{url}: HTTP 404")
        return files[url]

    get.asked = asked
    return get


def signed(repomd, signature, key):
    assert (signature, key) == (b"signature", b"key")


def test_every_package_is_verified_and_written(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))
    written = sources.collect([package()], tmp_path, getter(files), signed)
    assert [p.name for p in written] == ["systemd-239-82.el8_10.20.src.rpm"]
    assert written[0].read_bytes() == files[REPO + "Packages/systemd-239-82.el8_10.20.src.rpm"]


def test_every_problem_is_reported_and_nothing_unverified_is_written(tmp_path):
    files = repository(
        ("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")),
        ("pcre2", "10.32", "4.el8_10", rpm("pcre2", "10.33", "1.el8")),  # the RPM is another build than the list says
    )
    files[REPO + "Packages/systemd-239-82.el8_10.20.src.rpm"] += b"tampered"
    wanted = [package(), package("pcre2", "10.32", "4.el8_10"), package("libusbx", "1.0.30", "1.el8_10")]
    with pytest.raises(sources.SourceError) as e:
        sources.collect(wanted, tmp_path, getter(files), signed)
    lines = str(e.value).splitlines()
    assert any("systemd" in line and "sha256 does not match" in line for line in lines)
    assert any("pcre2" in line and "the RPM says" in line for line in lines)
    assert any("libusbx" in line and "not in" in line for line in lines)
    assert list(tmp_path.iterdir()) == []


def test_a_repository_whose_metadata_does_not_match_its_signed_index(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")), primary_checksum="0")
    with pytest.raises(sources.SourceError, match="checksum does not match repomd.xml"):
        sources.collect([package()], tmp_path, getter(files), signed)


def test_a_bad_signature_or_a_missing_index(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))

    def unsigned(repomd, signature, key):
        raise sources.SourceError("repomd.xml is not signed by AlmaLinux 8's key")

    with pytest.raises(sources.SourceError, match="not signed"):
        sources.collect([package()], tmp_path, getter(files), unsigned)
    del files[REPO + "repodata/repomd.xml"]
    with pytest.raises(sources.SourceError, match="HTTP 404"):
        sources.collect([package()], tmp_path, getter(files), signed)
    files = repository()
    files[REPO + "repodata/repomd.xml"] = b'<repomd xmlns="http://linux.duke.edu/metadata/repo"/>'
    with pytest.raises(sources.SourceError, match="no primary metadata"):
        sources.collect([package()], tmp_path, getter(files), signed)


def test_a_repository_that_names_the_file_otherwise(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))
    wanted = {**package(), "file": "systemd-other.src.rpm"}
    with pytest.raises(sources.SourceError, match="names it"):
        sources.collect([wanted], tmp_path, getter(files), signed)


def test_nothing_to_attach_fetches_nothing(tmp_path):
    get = getter({})
    assert sources.collect([], tmp_path, get, signed) == [] and get.asked == []


def test_rpm_headers():
    tags = sources.rpm_tags(rpm("util-linux", "2.32.1", "48.el8_10"))
    assert (tags[1000], tags[1001], tags[1002]) == ("util-linux", "2.32.1", "48.el8_10")
    with pytest.raises(sources.SourceError, match="not an RPM"):
        sources.rpm_tags(b"PK\x03\x04")
    with pytest.raises(sources.SourceError, match="broken RPM header"):
        sources.rpm_tags(b"\xed\xab\xee\xdb" + b"\0" * 200)


class Done:
    def __init__(self, code=0, out=""):
        self.returncode, self.stdout = code, out


VALID = f"[GNUPG:] VALIDSIG ABC 2026-12-21 1 0 4 0 1 8 00 {sources.KEY_FINGERPRINT}"


def gpg_says(monkeypatch, code, *lines):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return Done(code, "\n".join(lines) + "\n") if "--verify" in command else Done()

    monkeypatch.setattr(sources.subprocess, "run", run)
    return calls


@pytest.mark.parametrize("word", ["EXPKEYSIG", "REVKEYSIG", "EXPSIG"])
def test_a_signature_by_an_expired_or_revoked_key_is_refused_though_gpg_exits_0(monkeypatch, word):
    """gpg exits 0 and reports VALIDSIG for these: the status words decide."""
    gpg_says(monkeypatch, 0, f"[GNUPG:] {word} 2AE81E8ACED7258B AlmaLinux OS 8", VALID)
    with pytest.raises(sources.SourceError, match=rf"\({word}\)"):
        sources.verify_signature(b"repomd", b"asc", b"key", gpg="gpg")


def test_the_signature_is_checked_against_the_pinned_key(monkeypatch):
    calls = gpg_says(monkeypatch, 0, "[GNUPG:] NEWSIG", "[GNUPG:] GOODSIG 2AE81E8ACED7258B AlmaLinux OS 8", VALID)
    sources.verify_signature(b"repomd", b"asc", b"key", gpg="gpg")
    assert calls[0][:4] == ["gpg", "--batch", "--quiet", "--import"] and "--verify" in calls[1]
    gpg_says(monkeypatch, 0, "[GNUPG:] GOODSIG X", "[GNUPG:] VALIDSIG A 1 2 3 4 5 6 7 8 OTHERKEY")
    with pytest.raises(sources.SourceError, match="not signed"):
        sources.verify_signature(b"repomd", b"asc", b"key", gpg="gpg")
    gpg_says(monkeypatch, 1, "[GNUPG:] BADSIG X")
    with pytest.raises(sources.SourceError, match=r"not signed .*\(BADSIG\)"):
        sources.verify_signature(b"repomd", b"asc", b"key", gpg="gpg")
    gpg_says(monkeypatch, 0, VALID)  # VALIDSIG alone is not enough
    with pytest.raises(sources.SourceError, match="not signed"):
        sources.verify_signature(b"repomd", b"asc", b"key", gpg="gpg")
    monkeypatch.setattr(sources.shutil, "which", lambda name: None)
    with pytest.raises(sources.SourceError, match="gpg is needed"):
        sources.verify_signature(b"repomd", b"asc", b"key")


def test_fetch(tmp_path):
    f = tmp_path / "x.src.rpm"
    f.write_bytes(b"data")
    assert sources.fetch(f.as_uri()) == b"data"
    sleeps = []
    with pytest.raises(sources.SourceError, match="tried 3 times"):
        sources.fetch((tmp_path / "missing").as_uri(), sleep=sleeps.append)
    assert sleeps == [5.0, 10.0]


class Reply:
    def __init__(self, status=200, body=b"rpm", fail_read=None):
        self.status, self.body, self.fail_read = status, body, fail_read

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        if self.fail_read:
            raise self.fail_read
        return self.body


def answers(monkeypatch, *replies):
    """urlopen gives these replies (or raises these errors) in turn."""
    pending = list(replies)

    def urlopen(request, timeout):
        reply = pending.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr(sources.urllib.request, "urlopen", urlopen)
    return pending


def http_error(code):
    return sources.urllib.error.HTTPError("https://vault.example/x", code, "status", {}, None)


def test_fetch_tries_again_after_a_cut_off_reply_a_dropped_connection_or_a_server_error(monkeypatch):
    sleeps = []
    answers(
        monkeypatch,
        Reply(fail_read=sources.http.client.IncompleteRead(b"rp", 1)),
        ConnectionResetError("reset by peer"),
        Reply(body=b"the rpm"),
    )
    assert sources.fetch("https://vault.example/x", sleep=sleeps.append) == b"the rpm"
    assert sleeps == [5.0, 10.0]
    answers(monkeypatch, http_error(503), Reply(status=206), http_error(502))
    with pytest.raises(sources.SourceError, match=r"HTTP 502 \(tried 3 times\)"):
        sources.fetch("https://vault.example/x", sleep=sleeps.append)
    answers(monkeypatch, http_error(429), Reply())
    assert sources.fetch("https://vault.example/x", sleep=sleeps.append) == b"rpm"


def test_fetch_gives_up_at_once_on_a_missing_file(monkeypatch):
    sleeps = []
    left = answers(monkeypatch, http_error(404), Reply())
    with pytest.raises(sources.SourceError, match="HTTP 404"):
        sources.fetch("https://vault.example/x", sleep=sleeps.append)
    assert sleeps == [] and len(left) == 1


def test_main(tmp_path, monkeypatch, capsys):
    listing = tmp_path / "SOURCES-linux-x86_64.json"
    listing.write_text(json.dumps([package()]))
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))
    monkeypatch.setattr(sources, "fetch", getter(files))
    monkeypatch.setattr(sources, "verify_signature", signed)
    assert sources.main(["--list", str(listing), "--out", str(tmp_path / "dist")]) == 0
    assert "1 source packages verified" in capsys.readouterr().out
    files.pop(REPO + "Packages/systemd-239-82.el8_10.20.src.rpm")
    assert sources.main(["--list", str(listing), "--out", str(tmp_path / "dist2")]) == 1
    assert capsys.readouterr().err.startswith("sources: ")


@pytest.mark.skipif(sys.platform == "win32", reason="gpg is not on the Windows runners")
def test_gpg_runs_when_present(monkeypatch):
    """With the real gpg: rubbish is not a valid signature (no network needed)."""
    if not sources.shutil.which("gpg"):
        pytest.skip("no gpg here")
    with pytest.raises(sources.SourceError, match="not signed"):
        sources.verify_signature(b"repomd", b"not a signature", b"not a key")
    assert subprocess.run(["gpg", "--version"], capture_output=True).returncode == 0


def test_malformed_metadata_and_packages_are_source_errors_not_tracebacks(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))
    broken = dict(files)
    broken[REPO + "repodata/repomd.xml"] = (
        b'<repomd xmlns="http://linux.duke.edu/metadata/repo">'
        b'<data type="primary"><checksum>0</checksum></data></repomd>'
    )
    with pytest.raises(sources.SourceError, match="malformed repomd.xml"):
        sources.collect([package()], tmp_path, getter(broken), signed)
    broken[REPO + "repodata/repomd.xml"] = b"<repomd"
    with pytest.raises(sources.SourceError, match="malformed repomd.xml"):
        sources.collect([package()], tmp_path, getter(broken), signed)
    primary = gzip.compress(
        b'<metadata xmlns="http://linux.duke.edu/metadata/common"><package><name>systemd</name><arch>src</arch>'
        b'<checksum type="sha256">0</checksum></package></metadata>'
    )
    broken = repository(primary_checksum=hashlib.sha256(primary).hexdigest())
    broken[REPO + "repodata/abc-primary.xml.gz"] = primary
    with pytest.raises(sources.SourceError, match="malformed primary metadata"):
        sources.collect([package()], tmp_path, getter(broken), signed)
    cut = files[REPO + "Packages/systemd-239-82.el8_10.20.src.rpm"][:-12]
    with pytest.raises(sources.SourceError, match="broken RPM header"):
        sources.rpm_tags(cut)


def test_a_failing_repository_is_read_once_and_named_for_every_package(tmp_path):
    files = repository(("systemd", "239", "82.el8_10.20", rpm("systemd", "239", "82.el8_10.20")))
    del files[REPO + "repodata/repomd.xml"]
    get = getter(files)
    with pytest.raises(sources.SourceError) as e:
        sources.collect([package(), package("pcre2", "10.32", "4.el8_10")], tmp_path, get, signed)
    assert get.asked.count(REPO + "repodata/repomd.xml") == 1
    assert [line.split(":")[0] for line in str(e.value).splitlines()] == [
        "systemd-239-82.el8_10.20.src.rpm",
        "pcre2-10.32-4.el8_10.src.rpm",
    ]

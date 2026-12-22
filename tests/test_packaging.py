"""The release packaging script (scripts/package.py)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("package", ROOT / "scripts" / "package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def licences(tmp_path, *platforms):
    files = []
    for platform in platforms:
        f = tmp_path / f"THIRD_PARTY_LICENSES-{platform}.txt"
        f.write_text(f"Third-party licences of the Pulsar Mouse Plugin 1.2.3 binaries for {platform}\n...\n")
        files.append(f)
    return files


@pytest.fixture
def binaries(tmp_path):
    win, mac = tmp_path / "PulsarMouse.exe", tmp_path / "PulsarMouse"
    win.write_bytes(b"MZ windows")
    mac.write_bytes(b"\xcf\xfa\xed\xfe macos")
    return win, mac


def test_versions_agree():
    assert package.check_version(None) == package.check_version("v" + package.versions()["pyproject.toml"])


def test_wrong_tag_fails():
    with pytest.raises(SystemExit, match="does not match"):
        package.check_version("v9.9.9")


def test_disagreeing_files_fail(tmp_path):
    root = tmp_path / "repo"
    shutil.copytree(ROOT / package.PLUGIN, root / package.PLUGIN)
    shutil.copy(ROOT / "pyproject.toml", root / "pyproject.toml")
    manifest = root / package.PLUGIN / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["Version"] = "0.0.0-other"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit, match="mismatch"):
        package.check_version(None, root)


def test_plugin_zip_has_the_folder_and_both_binaries(tmp_path, binaries):
    win, mac = binaries
    out = package.package_plugin(
        win, mac, tmp_path / "out.zip", require_all=True, licenses=licences(tmp_path, "windows-x86_64", "macos-arm64")
    )
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert f"{package.PLUGIN}/manifest.json" in names
        assert f"{package.PLUGIN}/PulsarMouse.exe" in names
        mac_info = z.getinfo(f"{package.PLUGIN}/PulsarMouse")
        assert stat.S_IMODE(mac_info.external_attr >> 16) == 0o755
        licences_info = z.getinfo(f"{package.PLUGIN}/{package.LICENSES_NAME}")
        assert stat.S_IMODE(licences_info.external_attr >> 16) == 0o644  # readable by everyone after unzipping
        assert not any("/logs/" in n for n in names)
        assert all(n.startswith(package.PLUGIN + "/") for n in names)


def test_manifest_names_the_packaged_binaries():
    manifest = json.loads((ROOT / package.PLUGIN / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["CodePathWin"] == package.WIN_EXE
    assert manifest["CodePathMac"] == package.MAC_BIN
    assert {o["Platform"] for o in manifest["OS"]} == {"windows", "mac"}


def test_release_needs_both_binaries(tmp_path, binaries):
    win, _ = binaries
    with pytest.raises(SystemExit, match="both"):
        package.package_plugin(
            win,
            None,
            tmp_path / "out.zip",
            require_all=True,
            licenses=licences(tmp_path, "windows-x86_64", "macos-arm64"),
        )
    assert package.package_plugin(
        win,
        None,
        tmp_path / "win-only.zip",
        require_all=False,
        licenses=licences(tmp_path, "windows-x86_64", "macos-arm64"),
    ).exists()


def test_missing_binary_fails(tmp_path):
    with pytest.raises(SystemExit, match="not found"):
        package.package_plugin(
            tmp_path / "nope.exe",
            None,
            tmp_path / "out.zip",
            require_all=False,
            licenses=licences(tmp_path, "windows-x86_64", "macos-arm64"),
        )
    with pytest.raises(SystemExit, match="give"):
        package.package_plugin(
            None,
            None,
            tmp_path / "out.zip",
            require_all=False,
            licenses=licences(tmp_path, "windows-x86_64", "macos-arm64"),
        )


def test_cli_archive_for_linux_has_the_udev_rule(tmp_path):
    binary = tmp_path / "pulsar-mouse"
    binary.write_bytes(b"\x7fELF cli")
    out = package.package_cli(binary, "linux-x86_64", tmp_path, "1.2.3", licenses=licences(tmp_path, "linux-x86_64"))
    assert out.name == "pulsar-mouse-1.2.3-linux-x86_64.tar.gz"
    with tarfile.open(out) as tar:
        members = {m.name: m for m in tar.getmembers()}
        folder = "pulsar-mouse-1.2.3-linux-x86_64"
        assert members[f"{folder}/pulsar-mouse"].mode == 0o755
        assert f"{folder}/70-pulsar-mouse.rules" in members
        readme = tar.extractfile(f"{folder}/README.txt").read().decode()
        assert "udevadm" in readme and "1.2.3" in readme


def test_cli_archive_for_windows_is_a_zip_without_the_udev_rule(tmp_path):
    binary = tmp_path / "pulsar-mouse.exe"
    binary.write_bytes(b"MZ cli")
    out = package.package_cli(
        binary, "windows-x86_64", tmp_path, "1.2.3", licenses=licences(tmp_path, "windows-x86_64")
    )
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
    assert out.suffix == ".zip"
    assert "pulsar-mouse-1.2.3-windows-x86_64/pulsar-mouse.exe" in names
    assert not any(n.endswith(".rules") for n in names)


def test_cli_archive_for_macos(tmp_path):
    binary = tmp_path / "pulsar-mouse"
    binary.write_bytes(b"\xcf\xfa\xed\xfe cli")
    out = package.package_cli(binary, "macos-arm64", tmp_path, "1.2.3", licenses=licences(tmp_path, "macos-arm64"))
    with tarfile.open(out) as tar:
        names = tar.getnames()
    assert out.name.endswith("macos-arm64.tar.gz") and not any(n.endswith(".rules") for n in names)


def test_main_entry(tmp_path, binaries, capsys):
    win, mac = binaries
    out = tmp_path / "plugin.zip"
    files = [str(f) for f in licences(tmp_path, "windows-x86_64", "macos-arm64")]
    args = ["plugin", "--win", str(win), "--mac", str(mac), "--require-all", "--out", str(out)]
    assert package.main([*args, "--licenses", files[0], "--licenses", files[1]]) == 0
    assert out.exists() and "wrote" in capsys.readouterr().out


def test_every_archive_carries_the_license_and_the_notices(tmp_path, binaries):
    win, mac = binaries
    with zipfile.ZipFile(
        package.package_plugin(
            win, mac, tmp_path / "p.zip", require_all=True, licenses=licences(tmp_path, "windows-x86_64", "macos-arm64")
        )
    ) as z:
        names = set(z.namelist())
        assert {f"{package.PLUGIN}/LICENSE", f"{package.PLUGIN}/THIRD_PARTY_NOTICES.md"} <= names
        text = z.read(f"{package.PLUGIN}/THIRD_PARTY_LICENSES.txt").decode()
        assert "binaries for windows-x86_64" in text and "binaries for macos-arm64" in text
        assert z.read(f"{package.PLUGIN}/LICENSE") == (ROOT / "LICENSE").read_bytes()
    for platform, name in (("linux-x86_64", "pulsar-mouse"), ("windows-x86_64", "pulsar-mouse.exe")):
        binary = tmp_path / name
        binary.write_bytes(b"cli")
        out = package.package_cli(binary, platform, tmp_path / platform, "1.2.3", licenses=licences(tmp_path, platform))
        folder = f"pulsar-mouse-1.2.3-{platform}"
        if out.suffix == ".zip":
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
        else:
            with tarfile.open(out) as tar:
                names = set(tar.getnames())
        assert {f"{folder}/LICENSE", f"{folder}/THIRD_PARTY_NOTICES.md", f"{folder}/THIRD_PARTY_LICENSES.txt"} <= names


def test_the_notices_name_what_the_binaries_bundle():
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for bundled in (
        "MiraboxSpace",
        "Pillow",
        "websocket-client",
        "Apache-2.0",
        "hidapi",
        "libusb",
        "libudev",
        "LGPL-2.1",
        "OpenSSL",
        "PyInstaller",
        "Python Software Foundation",
        "THIRD_PARTY_LICENSES.txt",
    ):
        assert bundled in notices, bundled


def test_the_full_licence_texts_are_required(tmp_path, binaries):
    win, mac = binaries
    with pytest.raises(SystemExit, match="licence texts"):
        package.package_plugin(win, mac, tmp_path / "p.zip", require_all=False, licenses=[])
    with pytest.raises(SystemExit, match="not found"):
        package.package_plugin(win, mac, tmp_path / "p.zip", require_all=False, licenses=[tmp_path / "nope.txt"])
    with pytest.raises(SystemExit, match="macos"):  # a release zip carries both binaries: the texts of both
        package.package_plugin(
            win, mac, tmp_path / "p.zip", require_all=True, licenses=licences(tmp_path, "windows-x86_64")
        )
    binary = tmp_path / "pulsar-mouse"
    binary.write_bytes(b"cli")
    with pytest.raises(SystemExit, match="licence texts"):
        package.package_cli(binary, "linux-x86_64", tmp_path, "1.2.3", licenses=[])


@pytest.mark.parametrize("spec", ["main.spec", "cli.spec"])
def test_the_specs_leave_the_universal_c_runtime_out_on_windows(spec):
    """The Universal C run-time ships with Windows 10 and later; a PATH folder (a JDK) must not add it."""
    import re

    source = (ROOT / spec).read_text(encoding="utf-8")
    namespace = {"re": re}
    exec(source[source.index("def is_ucrt") : source.rindex("if sys.platform == 'win32':")], namespace)
    is_ucrt = namespace["is_ucrt"]
    for name in (
        "api-ms-win-core-console-l1-1-0.dll",
        "API-MS-Win-CRT-Runtime-l1-1-0.dll",
        "ucrtbase.dll",
        "x\\ucrtbase.dll",
    ):
        assert is_ucrt(name), name
    for name in ("VCRUNTIME140.dll", "python312.dll", "libcrypto-3-x64.dll", "hid.cp312-win_amd64.pyd"):
        assert not is_ucrt(name), name
    assert "a.binaries = [b for b in a.binaries if not is_ucrt(b[0])]" in source

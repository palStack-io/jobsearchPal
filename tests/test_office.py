"""Finding LibreOffice on Linux, macOS and Windows, and the fonts a Mac's headless LibreOffice needs."""
import os
import stat
import sys
from pathlib import Path

import pytest

from autoapply import office


def _exe(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("#!/bin/sh\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


@pytest.fixture
def clean(monkeypatch):
    for v in ("AUTOAPPLY_SOFFICE", "AUTOAPPLY_OFFICE_DIR"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(office.shutil, "which", lambda n: None)
    monkeypatch.setattr(office, "_candidates", lambda: [])
    return monkeypatch


def test_named_program_wins(tmp_path, clean):
    p = _exe(tmp_path / "my soffice")
    clean.setenv("AUTOAPPLY_SOFFICE", str(p))
    assert office.find() == str(p)
    clean.setenv("AUTOAPPLY_SOFFICE", str(tmp_path / "missing"))
    assert office.find() is None  # a name that isn't there means none, not some other copy


def test_none_when_nothing_is_installed(clean):
    assert office.find() is None
    assert office.convert(Path("x.docx")) is None


def test_on_path(clean):
    clean.setattr(office.shutil, "which", lambda n: "/usr/bin/soffice" if n == "soffice" else None)
    assert office.find() == "/usr/bin/soffice"


def test_the_apps_own_copy_comes_first(tmp_path, clean):
    clean.setattr(office.shutil, "which", lambda n: "/usr/bin/soffice")
    clean.setenv("AUTOAPPLY_OFFICE_DIR", str(tmp_path / "office"))
    if sys.platform == "darwin":
        mine = _exe(tmp_path / "office" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice")
    elif os.name == "nt":
        mine = _exe(tmp_path / "office" / "program" / "soffice.exe")
    else:
        mine = _exe(tmp_path / "office" / "program" / "soffice")
    assert office.find() == str(mine)


@pytest.mark.skipif(os.name == "nt", reason="the Mac list, built with POSIX paths")
def test_mac_install_folders(monkeypatch):
    monkeypatch.setattr(office.sys, "platform", "darwin")
    assert Path("/Applications/LibreOffice.app/Contents/MacOS/soffice") in office._candidates()


@pytest.mark.skipif(os.name != "nt", reason="Windows paths")
def test_windows_install_folders(monkeypatch):
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    assert Path(r"C:\Program Files\LibreOffice\program\soffice.exe") in office._candidates()


@pytest.mark.skipif(os.name == "nt", reason="a Mac simulated with POSIX paths")
def test_mac_app_gets_a_fonts_file(tmp_path, monkeypatch):
    monkeypatch.setattr(office.sys, "platform", "darwin")
    monkeypatch.setattr(office, "lo_profile_dir", lambda: tmp_path / "lo-profile-501")
    conf = office._mac_fonts_conf("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    text = conf.read_text()
    assert "/System/Library/Fonts/Supplemental" in text
    assert "/Applications/LibreOffice.app/Contents/Resources/fonts/truetype" in text
    assert office._mac_fonts_conf("/opt/homebrew/bin/soffice") is None  # not an .app: it has its own fontconfig
    monkeypatch.setattr(office.sys, "platform", "linux")
    assert office._mac_fonts_conf("/Applications/LibreOffice.app/Contents/MacOS/soffice") is None


def test_convert_runs_with_profile_and_fonts(tmp_path, monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, env=kw["env"])
        (tmp_path / "cv.pdf").write_bytes(b"%PDF")

    monkeypatch.setattr(office.subprocess, "run", run)
    monkeypatch.setattr(office.sys, "platform", "darwin")
    monkeypatch.setattr(office, "lo_profile_dir", lambda: tmp_path / "lo-profile-501")
    out = office.convert(tmp_path / "cv.docx", soffice="/Applications/LibreOffice.app/Contents/MacOS/soffice")
    assert out == tmp_path / "cv.pdf"
    assert seen["cmd"][1].startswith("-env:UserInstallation=file://") and "--headless" in seen["cmd"]
    assert seen["env"]["FONTCONFIG_FILE"].endswith("-fonts.conf")


def test_convert_failure_is_none(tmp_path, monkeypatch):
    def boom(cmd, **kw):
        raise office.subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(office.subprocess, "run", boom)
    assert office.convert(tmp_path / "cv.docx", soffice="/usr/bin/soffice") is None


# ---- the pinned download ------------------------------------------------------------------------------------------

import contextlib  # noqa: E402
import hashlib  # noqa: E402

import httpx  # noqa: E402


def _fake_stream(pages: dict):
    @contextlib.contextmanager
    def stream(method, url, **kw):
        body = pages.get(url)
        r = httpx.Response(404 if body is None else 200, content=body or b"", request=httpx.Request(method, url))
        yield r
    return stream


def test_fetch_checks_the_sum(tmp_path, monkeypatch):
    body = b"pretend dmg"
    monkeypatch.setattr(httpx, "stream", _fake_stream({"https://x/lo.dmg": body}))
    assert office.fetch("https://x/lo.dmg", tmp_path / "a", hashlib.sha256(body).hexdigest(), None) is True
    assert (tmp_path / "a").read_bytes() == body
    with pytest.raises(office.DownloadError, match="checksum"):
        office.fetch("https://x/lo.dmg", tmp_path / "b", "0" * 64, None)
    assert not (tmp_path / "b").exists()  # a bad file is not kept
    assert office.fetch("https://x/gone.dmg", tmp_path / "c", "0" * 64, None) is False


@pytest.mark.skipif(os.name == "nt", reason="a Mac simulated with POSIX paths")
def test_download_falls_back_to_the_archive_and_unpacks(tmp_path, monkeypatch):
    body = b"pretend dmg"
    key = "mac-arm64"
    monkeypatch.setattr(office, "platform_key", lambda: key)
    monkeypatch.setitem(office.PINNED, key, (office.PINNED[key][0], hashlib.sha256(body).hexdigest()))
    stable, archive = office.urls(key)
    assert "/stable/26.8.3/" in stable and "/old/26.8.3.1/" in archive and archive.endswith("26.8.3.1_MacOS_aarch64.dmg")
    monkeypatch.setattr(httpx, "stream", _fake_stream({archive: body}))  # the mirrors moved on to a newer release
    monkeypatch.setattr(office.sys, "platform", "darwin")
    unpacked = []

    def unpack(f, dest):
        unpacked.append(f.read_bytes())
        _exe(dest / "LibreOffice.app" / "Contents" / "MacOS" / "soffice")
    monkeypatch.setattr(office, "_unpack_mac", unpack)
    dest = tmp_path / "office"
    got = office.download(dest)
    assert got.endswith("LibreOffice.app/Contents/MacOS/soffice") and unpacked == [body]
    assert not (tmp_path / "office.download").exists()  # the dmg is removed once unpacked
    assert office.download(dest) == got and len(unpacked) == 1  # already there: no second download


def test_download_says_why_it_cant(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_OFFICE_DIR", raising=False)
    with pytest.raises(office.DownloadError, match="no folder"):
        office.download()
    monkeypatch.setattr(office, "platform_key", lambda: None)
    with pytest.raises(office.DownloadError, match="package manager"):
        office.download(tmp_path)
    monkeypatch.setattr(office, "platform_key", lambda: "mac-arm64")
    monkeypatch.setattr(httpx, "stream", _fake_stream({}))
    with pytest.raises(office.DownloadError, match="isn't at its download address"):
        office.download(tmp_path / "o")


def test_pins_are_full_checksums():
    for path, sha in office.PINNED.values():
        assert len(sha) == 64 and int(sha, 16) >= 0 and "{v}" in path


def test_download_ignores_a_system_copy(tmp_path, monkeypatch):
    # An older LibreOffice in /Applications or Program Files is not the app's own: the pinned one is still fetched,
    # and a failed unpack is not hidden by the system copy.
    system = _exe(tmp_path / "Applications" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice")
    monkeypatch.setattr(office, "_candidates", lambda: [system])
    monkeypatch.setattr(office.sys, "platform", "darwin")
    monkeypatch.setattr(office, "platform_key", lambda: "mac-arm64")
    fetched = []
    monkeypatch.setattr(office, "fetch", lambda u, to, want, progress, what="LibreOffice": fetched.append(u) or True)
    monkeypatch.setattr(office, "_unpack_mac", lambda f, dest: None)  # unpacks nothing
    with pytest.raises(office.DownloadError, match="isn't where it should be"):
        office.download(tmp_path / "office")
    assert len(fetched) == 1

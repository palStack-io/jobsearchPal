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
    monkeypatch.setattr(office, "_candidates", lambda home: [] if home is None else office.__dict__["_real"](home))
    return monkeypatch


office._real = office._candidates  # the real list, for the app-folder cases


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
    assert Path("/Applications/LibreOffice.app/Contents/MacOS/soffice") in office._candidates(None)


@pytest.mark.skipif(os.name != "nt", reason="Windows paths")
def test_windows_install_folders(monkeypatch):
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    assert Path(r"C:\Program Files\LibreOffice\program\soffice.exe") in office._candidates(None)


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

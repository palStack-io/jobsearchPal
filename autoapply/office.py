"""Finding LibreOffice and making PDFs with it, on Linux, macOS and Windows.

PDFs come only from LibreOffice (decided 2026-12-02). A server or Docker install has `soffice` on PATH. A Mac or
Windows computer usually has it in its standard install folder, which is not on PATH, and the desktop app keeps its
own copy in the app's data folder (AUTOAPPLY_OFFICE_DIR). AUTOAPPLY_SOFFICE names one program outright.

On a Mac, headless LibreOffice from an .app reads no system fonts (Georgia and Helvetica come out as Linux Libertine),
so the conversion gets a fontconfig file that lists the system font folders and LibreOffice's own."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT = 180


def lo_profile_dir() -> Path:
    """LibreOffice's own profile folder. A user id with no home (Docker) can't make one in the home folder, so it goes in
    the temp folder, named for the user. Windows has no os.getuid: the user name there (its temp folder is per user)."""
    who = os.getuid() if hasattr(os, "getuid") else (os.environ.get("USERNAME") or "user")
    return Path(tempfile.gettempdir()) / f"lo-profile-{who}"


def _candidates(home: Path | None) -> list[Path]:
    """Where an installed LibreOffice's program sits, most likely first, for this system."""
    out: list[Path] = []
    if sys.platform == "darwin":
        if home:
            out.append(home / "LibreOffice.app" / "Contents" / "MacOS" / "soffice")
        out += [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
                Path.home() / "Applications" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice"]
    elif os.name == "nt":
        if home:
            out += [home / "program" / "soffice.exe", *home.glob("*/program/soffice.exe")]
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                out += [Path(base) / "LibreOffice" / "program" / "soffice.exe",
                        Path(base) / "Programs" / "LibreOffice" / "program" / "soffice.exe"]
    else:
        if home:
            out.append(home / "program" / "soffice")
        out += [Path("/usr/bin/soffice"), Path("/usr/lib/libreoffice/program/soffice"),
                Path("/opt/libreoffice/program/soffice")]
    return out


def home() -> Path | None:
    """The app's own LibreOffice folder, when the desktop app set one."""
    v = os.environ.get("AUTOAPPLY_OFFICE_DIR")
    return Path(v) if v else None


def find() -> str | None:
    """The LibreOffice program to run, or None when there is none."""
    named = os.environ.get("AUTOAPPLY_SOFFICE")
    if named:
        return named if Path(named).is_file() else None
    h = home()
    if h:  # the app's own copy first: it is the version the app was tested with
        for p in _candidates(h)[:2]:
            if p.is_file():
                return str(p)
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for p in _candidates(None):
        if p.is_file():
            return str(p)
    return None


def _mac_fonts_conf(soffice: str) -> Path | None:
    """A fontconfig file for an .app's headless LibreOffice on a Mac (see the module note). None elsewhere."""
    if sys.platform != "darwin" or ".app/Contents/MacOS/" not in soffice:
        return None
    app_fonts = Path(soffice).parent.parent / "Resources" / "fonts" / "truetype"
    conf = lo_profile_dir().parent / f"{lo_profile_dir().name}-fonts.conf"
    text = f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
 <dir>{app_fonts}</dir><dir>/System/Library/Fonts</dir><dir>/System/Library/Fonts/Supplemental</dir>
 <dir>/Library/Fonts</dir><dir>~/Library/Fonts</dir><cachedir>~/Library/Caches/jobsearchpal-fontconfig</cachedir>
 <alias><family>Garamond</family><prefer><family>EB Garamond</family><family>Liberation Serif</family></prefer></alias>
 <alias><family>Segoe UI</family><prefer><family>Open Sans</family><family>Liberation Sans</family></prefer></alias>
 <alias><family>serif</family><prefer><family>Liberation Serif</family></prefer></alias>
 <alias><family>sans-serif</family><prefer><family>Liberation Sans</family></prefer></alias>
</fontconfig>
"""
    try:
        if not conf.exists() or conf.read_text() != text:
            conf.write_text(text)
    except OSError:
        return None
    return conf


def convert(docx: Path, outdir: Path | None = None, soffice: str | None = None) -> Path | None:
    """docx -> PDF beside it (or in outdir). None when LibreOffice is missing or fails."""
    soffice = soffice or find()
    if not soffice:
        return None
    outdir = outdir or docx.parent
    env = dict(os.environ)
    fc = _mac_fonts_conf(soffice)
    if fc:
        env["FONTCONFIG_FILE"] = str(fc)
    try:
        subprocess.run([soffice, f"-env:UserInstallation={lo_profile_dir().as_uri()}", "--headless", "--convert-to",
                        "pdf", "--outdir", str(outdir), str(docx)], capture_output=True, timeout=TIMEOUT, check=True, env=env)
    except (subprocess.SubprocessError, OSError):
        return None
    out = outdir / (docx.stem + ".pdf")
    return out if out.exists() else None

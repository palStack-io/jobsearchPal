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


def _own(home: Path) -> list[Path]:
    """Where the program sits in the app's own copy (only inside `home`)."""
    if sys.platform == "darwin":
        return [home / "LibreOffice.app" / "Contents" / "MacOS" / "soffice"]
    if os.name == "nt":
        return [home / "program" / "soffice.exe", *home.glob("*/program/soffice.exe")]
    return [home / "program" / "soffice"]


def _candidates() -> list[Path]:
    """Where an installed LibreOffice's program sits, most likely first, for this system."""
    out: list[Path] = []
    if sys.platform == "darwin":
        out += [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
                Path.home() / "Applications" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice"]
    elif os.name == "nt":
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                out += [Path(base) / "LibreOffice" / "program" / "soffice.exe",
                        Path(base) / "Programs" / "LibreOffice" / "program" / "soffice.exe"]
    else:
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
        for p in _own(h):
            if p.is_file():
                return str(p)
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for p in _candidates():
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


# ---------- the app's own copy: a pinned download -----------------------------------------------------------------

VERSION = "26.8.3"
_FULL = "26.8.3.1"  # the archive folder's name for the same files, once a newer release replaces it on the mirrors
PINNED = {  # (platform key) -> (file name, sha256 from The Document Foundation's .sha256 files, checked 2026-12-02)
    "mac-arm64": ("mac/aarch64/LibreOffice_{v}_MacOS_aarch64.dmg",
                  "66524a2350123ab7dfd48c76be86f3e8e371fb2e2acb606cd0e734e9aa455454"),
    "mac-x86_64": ("mac/x86_64/LibreOffice_{v}_MacOS_x86-64.dmg",
                   "b9d0061af6f447c2aa3a866a11a77d66e56fe1b7cbd7020442ade7a92a3a6f6b"),
    "win-x86_64": ("win/x86_64/LibreOffice_{v}_Win_x86-64.msi",
                   "0e6918c273eabbdbbd800ee0dacbbf130a14c13c2e4cec861b06dd59e015bf94"),
}


class DownloadError(RuntimeError):
    pass


def platform_key() -> str | None:
    import platform
    m = platform.machine().lower()
    if sys.platform == "darwin":
        return "mac-arm64" if m in ("arm64", "aarch64") else "mac-x86_64"
    if os.name == "nt" and m in ("amd64", "x86_64"):
        return "win-x86_64"
    return None  # Linux uses the system's package; Windows on ARM runs the x64 build only through emulation


def urls(key: str) -> list[str]:
    path, _ = PINNED[key]
    return [f"https://download.documentfoundation.org/libreoffice/stable/{VERSION}/{path.format(v=VERSION)}",
            f"https://downloadarchive.documentfoundation.org/libreoffice/old/{_FULL}/{path.format(v=_FULL)}"]


def fetch(url: str, to: Path, want: str, progress, what: str = "LibreOffice") -> bool:
    """Download url to `to`, checking the sha256 as it comes. False when the address doesn't answer."""
    import hashlib

    import httpx
    h = hashlib.sha256()
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(30, read=120)) as r:
            if r.status_code == 404:
                return False
            r.raise_for_status()
            total, done = int(r.headers.get("content-length") or 0), 0
            with open(to, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
    except httpx.HTTPError as e:
        raise DownloadError(f"the {what} download stopped: {e}") from e
    if h.hexdigest() != want:
        to.unlink(missing_ok=True)
        raise DownloadError(f"the {what} download didn't match its checksum, so it was thrown away")
    return True


def _unpack_mac(dmg: Path, dest: Path) -> None:
    mount = Path(tempfile.mkdtemp(prefix="jsp-lo-"))
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mount), str(dmg)],
                   check=True, capture_output=True, timeout=300)
    try:
        subprocess.run(["ditto", str(mount / "LibreOffice.app"), str(dest / "LibreOffice.app")],
                       check=True, capture_output=True, timeout=900)
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-quiet"], capture_output=True, timeout=120)


def _unpack_windows(msi: Path, dest: Path) -> None:
    """An administrative install unpacks the files without installing anything (no admin rights, no registry)."""
    subprocess.run(["msiexec", "/a", str(msi), "/qn", f"TARGETDIR={dest}"], check=True, capture_output=True, timeout=1800)
    found = next(iter(dest.glob("**/program/soffice.exe")), None)
    if found and found.parent.parent != dest:  # msiexec puts it under "LibreOffice/": lift it to dest/program
        for item in found.parent.parent.iterdir():
            item.rename(dest / item.name)


def download(dest: Path | None = None, progress=None) -> str:
    """Fetch the pinned LibreOffice into the app's folder and return its program. Already there: returned at once."""
    dest = dest or home()
    if dest is None:
        raise DownloadError("no folder for LibreOffice (AUTOAPPLY_OFFICE_DIR is not set)")
    key = platform_key()
    if key is None:
        raise DownloadError("this computer gets LibreOffice from its own package manager")
    for p in _own(dest):
        if p.is_file():
            return str(p)
    dest.mkdir(parents=True, exist_ok=True)
    part = dest.parent / (dest.name + ".download")
    part.mkdir(exist_ok=True)
    file = part / Path(PINNED[key][0]).name.format(v=VERSION)
    if not any(fetch(u, file, PINNED[key][1], progress) for u in urls(key)):
        raise DownloadError(f"LibreOffice {VERSION} isn't at its download address any more")
    try:
        (_unpack_mac if key.startswith("mac") else _unpack_windows)(file, dest)
    except (subprocess.SubprocessError, OSError) as e:
        raise DownloadError(f"LibreOffice was downloaded but couldn't be unpacked: {e}") from e
    shutil.rmtree(part, ignore_errors=True)
    for p in _own(dest):
        if p.is_file():
            return str(p)
    raise DownloadError("LibreOffice was unpacked but its program isn't where it should be")

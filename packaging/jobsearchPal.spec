# PyInstaller spec for the jobsearchPal desktop app (Phase 3.4). One folder, so start-up is quick and signing sees
# every file. Build with packaging/build-mac.sh (it pins the tools and signs); `pyinstaller packaging/jobsearchPal.spec`
# alone gives an unsigned build.
# -*- mode: python ; coding: utf-8 -*-
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

REPO = Path(SPECPATH).resolve().parent
VERSION = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
MAC = sys.platform == "darwin"

# The agent rules the app copies into the work folder on each launch (workfolder.sync reads them from sys._MEIPASS),
# and the example config the Setup page starts from.
datas = [
    (str(REPO / "CLAUDE.md"), "."),
    (str(REPO / "AGENTS.md"), "."),
    (str(REPO / "config.example.yaml"), "."),
    (str(REPO / "profile.example.yaml"), "."),
    (str(REPO / ".claude" / "settings.json"), ".claude"),
    (str(REPO / "prompts"), "prompts"),
]
datas += collect_data_files("autoapply")  # templates, static files, fonts, the yaml facts, fillers/scan.js
binaries = []
hiddenimports = collect_submodules("autoapply") + collect_submodules("uvicorn")
for pkg in ("playwright",):  # the driver (node) and its package
    d, b, h = collect_all(pkg)
    datas, binaries, hiddenimports = datas + d, binaries + b, hiddenimports + h
if MAC:
    hiddenimports += ["rumps"]

a = Analysis(
    [str(REPO / "packaging" / "entry.py")],
    pathex=[str(REPO)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="jobsearchPal",
    console=not MAC,  # Windows (Phase 4) needs a console program for the agents' shim; the Mac .app has none
    codesign_identity=None,  # build-mac.sh signs every file itself (node needs its own entitlement)
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="jobsearchPal")
if MAC:
    app = BUNDLE(
        coll,
        name="jobsearchPal.app",
        icon=str(REPO / "build" / "jobsearchPal.icns"),
        bundle_identifier="io.palstack.jobsearchpal",
        version=VERSION,
        info_plist={
            "CFBundleName": "jobsearchPal",
            "CFBundleDisplayName": "jobsearchPal",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSUIElement": True,  # a menu bar app: no Dock icon, no app menu
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "palStack. AGPL-3.0-or-later.",
        },
    )

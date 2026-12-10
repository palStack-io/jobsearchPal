"""The desktop app's build files stay in step with the code (Phase 3.4). Building itself is packaging/build-mac.sh and
the desktop-mac CI run; these only catch drift."""
import re
from pathlib import Path

from autoapply import workfolder

REPO = Path(__file__).resolve().parent.parent
SPEC = (REPO / "packaging" / "jobsearchPal.spec").read_text()


def test_every_file_the_app_syncs_is_in_the_bundle():
    for name in [*workfolder.AGENT_FILES, "config.example.yaml"]:
        parts = name.split("/")
        needle = " / ".join(f'"{p}"' for p in parts)
        assert f'REPO / {needle}' in SPEC, f"{name} is synced into the work folder but not bundled"


def test_playwright_is_pinned_like_the_docker_image():
    docker = re.search(r"playwright==([\d.]+)", (REPO / "Dockerfile").read_text()).group(1)
    mac = re.search(r'PLAYWRIGHT_VERSION="([\d.]+)"', (REPO / "packaging" / "build-mac.sh").read_text()).group(1)
    win = re.search(r'\$PlaywrightVersion = "([\d.]+)"', (REPO / "packaging" / "build-windows.ps1").read_text()).group(1)
    assert docker == mac == win
    py_mac = re.search(r'PYINSTALLER_VERSION="([\d.]+)"', (REPO / "packaging" / "build-mac.sh").read_text()).group(1)
    py_win = re.search(r'\$PyInstallerVersion = "([\d.]+)"', (REPO / "packaging" / "build-windows.ps1").read_text()).group(1)
    assert py_mac == py_win


def test_the_installer_is_per_user_and_keeps_the_persons_data():
    iss = (REPO / "packaging" / "jobsearchPal.iss").read_text()
    assert "PrivilegesRequired=lowest" in iss and r"DefaultDirName={localappdata}\Programs\jobsearchPal" in iss
    assert "UninstallDelete" not in iss  # the work folder (%LOCALAPPDATA%\jobsearchPal) stays on uninstall
    from autoapply import app
    assert f'Subkey: "{app.RUN_KEY}"; ValueType: none; ValueName: "{app.NAME}"; Flags: uninsdeletevalue' in iss


def test_the_app_is_a_menu_bar_app_with_the_right_name():
    assert '"LSUIElement": True' in SPEC and 'bundle_identifier="io.palstack.jobsearchpal"' in SPEC
    from autoapply import app
    assert app.LABEL == "io.palstack.jobsearchpal"


def test_both_builds_ship_the_same_window():
    mac = re.search(r'PYWEBVIEW_VERSION="([\d.]+)"', (REPO / "packaging" / "build-mac.sh").read_text()).group(1)
    win = re.search(r'"pywebview==([\d.]+)"', (REPO / "packaging" / "build-windows.ps1").read_text()).group(1)
    assert mac == win
    assert '"webview"' in SPEC  # its js and the WebView2 loader are collected, not left to a hook
    for smoke in ("smoke-mac.sh", "smoke-windows.ps1"):
        assert "window --root" in (REPO / "packaging" / smoke).read_text() and "--check" in (REPO / "packaging" / smoke).read_text()


def test_every_file_in_the_package_is_in_package_data():
    """The installed app (and so the desktop build, via collect_data_files) gets only the package-data globs. Ask's
    static/ask.js was left out once and the Mac app would not start (2026-12-10)."""
    import fnmatch
    import subprocess
    import tomllib

    globs = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["autoapply"]
    tracked = subprocess.run(["git", "ls-files", "autoapply"], cwd=REPO, capture_output=True, text=True,
                             check=True).stdout.split()
    left_out = []
    for path in tracked:
        rel = path.removeprefix("autoapply/")
        if rel.endswith(".py") or Path(rel).name in {".gitignore", "README.md"}:
            continue
        # setuptools globs don't cross folders: "static/*" matches static/a.js, not static/x/a.js
        if not any(fnmatch.fnmatch(rel, g) and rel.count("/") == g.count("/") for g in globs):
            left_out.append(rel)
    assert not left_out, f"not in pyproject package-data, so not in the app: {left_out}"


def test_both_builds_carry_the_send_to_pal_extension():
    """/leads/send/extension.zip zips extension/ beside the package: without it the download was an empty zip."""
    docker = (REPO / "Dockerfile").read_text()
    assert "COPY extension ./extension" in docker
    assert '(str(REPO / "extension"), "extension")' in SPEC

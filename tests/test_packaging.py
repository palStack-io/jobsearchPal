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
    build = re.search(r'PLAYWRIGHT_VERSION="([\d.]+)"', (REPO / "packaging" / "build-mac.sh").read_text()).group(1)
    assert docker == build


def test_the_app_is_a_menu_bar_app_with_the_right_name():
    assert '"LSUIElement": True' in SPEC and 'bundle_identifier="io.palstack.jobsearchpal"' in SPEC
    from autoapply import app
    assert app.LABEL == "io.palstack.jobsearchpal"

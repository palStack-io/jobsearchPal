"""The menu bar's template icons (packaging/make_icons.py draws them): one per state, shipped with the package."""
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_menu_bar_icons_exist_for_every_state_and_ship():
    from autoapply import app  # the states (tray.py and tray_win.py import rumps and pystray: not here)
    assert set(app.TITLES) == {"ready", "working", "needs_you"}
    for s in ("ready", "working", "needs"):
        for f in (f"{s}.png", f"{s}@2x.png", f"win-{s}.png"):
            assert (REPO / "autoapply" / "static" / "menubar" / f).stat().st_size > 50
    data = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["autoapply"]
    assert "static/menubar/*" in data

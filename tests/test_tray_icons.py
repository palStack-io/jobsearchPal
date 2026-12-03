"""The menu bar's template icons (packaging/make_icons.py draws them): one per state, shipped with the package."""
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_menu_bar_icons_exist_for_every_state_and_ship():
    # tray.py imports rumps (Mac only): read its state names from the file instead
    tray = (REPO / "autoapply" / "tray.py").read_text()
    states = re.findall(r'"(ready|working|needs_you)"', tray)
    assert set(states) == {"ready", "working", "needs_you"}
    for s in ("ready", "working", "needs"):
        for f in (f"{s}.png", f"{s}@2x.png"):
            assert (REPO / "autoapply" / "static" / "menubar" / f).stat().st_size > 50
    data = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["autoapply"]
    assert "static/menubar/*" in data

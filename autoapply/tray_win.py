"""The Windows tray for the desktop app: the same menu as the Mac menu bar (tray.py), on pystray (Phase 4.1).

pystray runs its own message loop on the main thread. The status check runs in a worker thread every few seconds and
swaps the icon (the mark in colour; packaging/make_icons.py draws win-<state>.png).
"""
from __future__ import annotations

import threading
from pathlib import Path

import pystray
from PIL import Image

from . import app
from .app import TITLES

ICONS = Path(__file__).resolve().parent / "static" / "menubar"


def image(state: str) -> Image.Image:
    return Image.open(ICONS / f"win-{'needs' if state == 'needs_you' else state}.png")


class Tray:
    def __init__(self, launcher: app.Launcher, note: str | None = None):
        self.launcher = launcher
        self.state = "ready"
        self._stop = threading.Event()
        self.note = note
        m = pystray.MenuItem
        self.icon = pystray.Icon(app.NAME, image("ready"), TITLES["ready"], menu=pystray.Menu(
            m(lambda _: TITLES[self.state], None, enabled=False),
            pystray.Menu.SEPARATOR,
            m("Open jobsearchPal", lambda: launcher.open_dashboard(), default=True),  # a click on the icon opens it
            m("Open in your browser", lambda: launcher.open_in_browser()),
            m("Run now", self.run_now),
            m("Pause the morning run", self.toggle_pause, checked=lambda _: app.paused(launcher.root)),
            pystray.Menu.SEPARATOR,
            m("Open your folder", lambda: launcher.open_folder()),
            m("Start at login", self.toggle_login, checked=lambda _: app.login_item_on()),
            pystray.Menu.SEPARATOR,
            m("Quit jobsearchPal", self.quit),
        ))

    def _watch(self):
        while not self._stop.wait(5):
            try:
                state = self.launcher.status()
            except Exception:  # noqa: BLE001  keep the tray alive; the dashboard shows what's wrong
                continue
            if state != self.state:
                self.state = state
                self.icon.icon = image(state)
                self.icon.title = TITLES[state]
                self.icon.update_menu()

    def _ready(self, icon):
        icon.visible = True
        threading.Thread(target=self._watch, name="tray-status", daemon=True).start()
        if self.note:
            icon.notify(self.note, app.NAME)
        self.launcher.open_dashboard()

    def run_now(self):
        if not self.launcher.run_now():
            self.icon.notify("This morning's run is already going.", app.NAME)
        else:
            self.state = "working"
            self.icon.icon = image("working")

    def toggle_pause(self):
        app.set_paused(self.launcher.root, not app.paused(self.launcher.root))

    def toggle_login(self):
        want = not app.login_item_on()
        app.save_app_settings(self.launcher.root, login=want)
        msg = app.set_login_item(want, app.bundle_path())
        if msg:
            self.icon.notify(msg, app.NAME)

    def quit(self):
        self._stop.set()
        self.launcher.stop()
        self.icon.stop()

    def run(self):
        self.icon.run(setup=self._ready)


def run(launcher: app.Launcher, note: str | None = None) -> None:
    Tray(launcher, note).run()

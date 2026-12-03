"""The Mac menu bar for the desktop app: a thin layer over app.Launcher (rumps, macOS only).

Everything here runs on the main thread, which AppKit owns. The slow status check (setup, AI sign-in, the run lock)
runs in a worker thread; the timer only copies its last answer into the menu.
"""
from __future__ import annotations

import threading
from pathlib import Path

import rumps

from . import app

TITLES = {"ready": "jobsearchPal", "working": "jobsearchPal: working on this morning's run",
          "needs_you": "jobsearchPal: needs you (finish setup)"}
ICONS = Path(__file__).resolve().parent / "static" / "menubar"  # packaging/make_icons.py draws them


def icon(state: str) -> str:
    """The template image for a state (black on clear; macOS tints it for light and dark menu bars)."""
    return str(ICONS / f"{'needs' if state == 'needs_you' else state}@2x.png")


class Tray(rumps.App):
    def __init__(self, launcher: app.Launcher, note: str | None = None):
        super().__init__(app.NAME, icon=icon("ready"), template=True, quit_button=None)
        self.launcher = launcher
        self.state = "ready"
        self.status_item = rumps.MenuItem(TITLES["ready"])
        self.pause_item = rumps.MenuItem("Pause the morning run", callback=self.toggle_pause)
        self.login_item = rumps.MenuItem("Start at login", callback=self.toggle_login)
        self.menu = [
            self.status_item, None,
            rumps.MenuItem("Open jobsearchPal", callback=lambda _: launcher.open_dashboard()),
            rumps.MenuItem("Run now", callback=self.run_now),
            self.pause_item, None,
            rumps.MenuItem("Open your folder", callback=lambda _: launcher.open_folder()),
            self.login_item, None,
            rumps.MenuItem("Quit jobsearchPal", callback=self.quit),
        ]
        self._sync_checks()
        self._checking = False
        rumps.Timer(self._tick, 5).start()
        if note:
            rumps.notification(app.NAME, "", note)
        launcher.open_dashboard()

    # -- status, computed off the main thread --
    def _tick(self, _timer):
        if not self._checking:
            self._checking = True
            threading.Thread(target=self._check, daemon=True).start()
        if self.icon != icon(self.state):
            self.icon = icon(self.state)
        self.status_item.title = TITLES[self.state]
        self._sync_checks()

    def _check(self):
        try:
            self.state = self.launcher.status()
        finally:
            self._checking = False

    def _sync_checks(self):
        self.pause_item.state = app.paused(self.launcher.root)
        self.pause_item.title = "Morning run paused (choose to resume)" if self.pause_item.state else "Pause the morning run"
        self.login_item.state = app.login_item_on()

    # -- menu actions --
    def run_now(self, _):
        if not self.launcher.run_now():
            rumps.notification(app.NAME, "", "This morning's run is already going.")
        else:
            self.state = "working"

    def toggle_pause(self, _):
        app.set_paused(self.launcher.root, not app.paused(self.launcher.root))
        self._sync_checks()

    def toggle_login(self, _):
        want = not app.login_item_on()
        app.save_app_settings(self.launcher.root, login=want)
        msg = app.set_login_item(want, app.bundle_path())
        if msg:
            rumps.alert(app.NAME, msg)
        self._sync_checks()

    def quit(self, _):
        self.launcher.stop()
        rumps.quit_application()


def run(launcher: app.Launcher, note: str | None = None) -> None:
    Tray(launcher, note).run()

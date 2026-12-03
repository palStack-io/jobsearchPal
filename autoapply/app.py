"""The desktop app's launcher (`autoapply app`): the dashboard and the morning run in one process, for the menu bar.

No GUI here: `tray.py` draws the menu and calls these. With `--no-tray` (tests, CI, a server that wants one process)
it runs the same way without a menu.

- One app at a time: a second launch opens the dashboard of the one already running and exits.
- The port is picked once (8787, else the next free one) and stored, so bookmarks and the sign-in cookie keep working.
- The dashboard and the scheduler run in background threads; the menu bar owns the main thread (AppKit needs it).
- Pause: the morning run is skipped while paused, and the skipped run is counted as done, so turning pause off
  doesn't start a missed run at once.
- Quit: the dashboard and scheduler stop. A morning run already going is left to finish on its own (it holds its own
  lock and log); stopping it halfway could leave a form half filled.
- Where things live (Phase 3.2, workfolder.py): the work folder is in Application Support (Mac) or %LOCALAPPDATA%
  (Windows); `Documents/jobsearchPal` holds links to the person's files and the tailored applications.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

from . import runlock

NAME = "jobsearchPal"
DEFAULT_PORT = 8787
LABEL = "io.palstack.jobsearchpal"  # the login item's name
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"  # Windows: the per-user start-at-login list
TITLES = {"ready": "jobsearchPal", "working": "jobsearchPal: working on this morning's run",
          "needs_you": "jobsearchPal: needs you (finish setup)"}  # the menu's status line, Mac and Windows


def default_root() -> Path:
    """The work folder: AUTOAPPLY_APP_ROOT (tests), else a Documents/jobsearchPal that is already a whole install
    (it has its own config.yaml: kept where it is), else the app's data place (workfolder.app_home)."""
    from . import workfolder
    env = os.environ.get("AUTOAPPLY_APP_ROOT")
    if env:
        return Path(env).expanduser()
    docs = workfolder.documents_folder()
    if (docs / "config.yaml").is_file():
        return docs
    return workfolder.app_home()


def _data(root: Path) -> Path:
    return root / "data"


# ---------- one app at a time, and its port ----------

def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _app_json(root: Path) -> Path:
    return _data(root) / "app.json"


def app_settings(root: Path) -> dict:
    """data/app.json: the stored port and whether to start at login (on unless the person turned it off)."""
    try:
        v = json.loads(_app_json(root).read_text())
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def save_app_settings(root: Path, **changes) -> None:
    _app_json(root).parent.mkdir(parents=True, exist_ok=True)
    _app_json(root).write_text(json.dumps({**app_settings(root), **changes}))


def stored_port(root: Path) -> int | None:
    try:
        return int(app_settings(root)["port"])
    except (KeyError, ValueError, TypeError):
        return None


def pick_port(root: Path, preferred: int = DEFAULT_PORT, tries: int = 50) -> int:
    """The stored port when it's free; else the first free one from `preferred` on, which is then stored."""
    for p in [stored_port(root), *range(preferred, preferred + tries)]:
        if p and port_free(p):
            if p != stored_port(root):
                save_app_settings(root, port=p)
            return p
    raise RuntimeError(f"no free port between {preferred} and {preferred + tries - 1}")


def lock_path(root: Path) -> Path:
    return _data(root) / "app.lock"


def url(port: int, path: str = "/") -> str:
    return f"http://127.0.0.1:{port}{path}"


# ---------- the folder ----------

def ensure_root(root: Path) -> None:
    """The folder and, on a first launch, the example config the dashboard's Setup page starts from."""
    for d in (root, root / "materials", _data(root)):
        d.mkdir(parents=True, exist_ok=True)
    example = root / "config.example.yaml"
    if not (root / "config.yaml").exists() and not example.exists():
        here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))  # the frozen app, or a checkout
        src = here / "config.example.yaml"
        if src.exists():
            example.write_text(src.read_text())


# ---------- pause ----------

def _paused_file(root: Path) -> Path:
    return _data(root) / "paused"


def paused(root: Path) -> bool:
    return _paused_file(root).exists()


def set_paused(root: Path, on: bool) -> None:
    f = _paused_file(root)
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("The morning run is paused from the menu bar. Delete this file, or choose Resume, to restart it.\n")
    else:
        f.unlink(missing_ok=True)


# ---------- the login item (Mac) ----------

def bundle_path(executable: str | None = None, platform: str | None = None) -> Path | None:
    """What starts the app: the .app on a Mac, the program itself on Windows. None when it isn't a frozen app."""
    if not getattr(sys, "frozen", False) and executable is None:
        return None
    exe = Path(executable or sys.executable)
    if (platform or sys.platform).startswith("win"):
        return exe if exe.suffix.lower() == ".exe" else None
    for p in exe.parents:
        if p.suffix == ".app":
            return p
    return None


def login_item_blocked(bundle: Path) -> str | None:
    """Why the app can't start at login from where it is: a download not yet moved to Applications runs from a
    temporary, read-only copy (App Translocation) or straight from the disk image."""
    s = str(bundle)
    if "/AppTranslocation/" in s or s.startswith("/Volumes/"):
        return "Move jobsearchPal to your Applications folder, then open it again, so it can start when you log in."
    return None


def login_plist(bundle: Path) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-g</string><string>-a</string><string>{_xml_escape(str(bundle))}</string></array>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
"""


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def login_item_file(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def set_login_item(on: bool, bundle: Path | None, home: Path | None = None) -> str | None:
    """Start at login, or stop. Rewritten on every launch, so a moved app keeps working. Returns a message for the
    person when it can't be done, else None."""
    if sys.platform.startswith("win") and home is None:
        return _set_run_key(on, bundle)
    f = login_item_file(home)
    if not on:
        f.unlink(missing_ok=True)
        return None
    if bundle is None:
        return "Starting at login works from the installed app only."
    why = login_item_blocked(bundle)
    if why:
        return why
    f.parent.mkdir(parents=True, exist_ok=True)
    text = login_plist(bundle)
    if not f.exists() or f.read_text() != text:
        f.write_text(text)
    return None


def login_item_on(home: Path | None = None) -> bool:
    if sys.platform.startswith("win") and home is None:
        return _run_key() is not None
    return login_item_file(home).exists()


# Windows: a value in the per-user Run key (no admin rights; Settings > Apps > Startup lists it and can turn it off).

def _run_key() -> str | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def _set_run_key(on: bool, exe: Path | None) -> str | None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if not on:
            try:
                winreg.DeleteValue(k, NAME)
            except OSError:
                pass
            return None
        if exe is None:
            return "Starting at login works from the installed app only."
        value = f'"{exe}"'
        if _run_key() != value:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, value)
    return None


# ---------- the running app ----------

class Launcher:
    """The dashboard (uvicorn in a thread) and the scheduler (a thread), started and stopped together."""

    def __init__(self, root: Path, port: int, run=None, say=lambda s: print(s, flush=True), folder: Path | None = None):
        self.root, self.port, self.say = root, port, say
        self.folder = folder  # what "Open your folder" opens: Documents/jobsearchPal, else materials/
        self._run = run  # tests replace the morning run
        self._stop = threading.Event()
        self.server = None
        self.threads: list[threading.Thread] = []
        self._manual: threading.Thread | None = None

    # -- start and stop --
    def start(self, serve: bool = True, schedule: bool = True) -> None:
        if serve:
            self._start_server()
        if schedule:
            t = threading.Thread(target=self._schedule, name="scheduler", daemon=True)
            t.start()
            self.threads.append(t)

    def _start_server(self) -> None:
        import uvicorn

        from . import config
        from .cli import KEEP_ALIVE_SECONDS
        from .db import DB
        from .web import make_app
        s = config.load(str(self.root / "config.yaml"), allow_example=True)
        db = DB(s.data_dir / "autoapply.db")
        cfg = uvicorn.Config(make_app(s, db), host="127.0.0.1", port=self.port, timeout_keep_alive=KEEP_ALIVE_SECONDS,
                             log_level="warning")
        self.server = uvicorn.Server(cfg)
        self.server.install_signal_handlers = lambda: None  # a thread can't take signals; quit goes through stop()
        t = threading.Thread(target=self.server.run, name="dashboard", daemon=True)
        t.start()
        self.threads.append(t)

    def wait_until_serving(self, timeout: float = 20.0) -> bool:
        import time
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.server is not None and self.server.started:
                return True
            time.sleep(0.05)
        return False

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        try:
            from . import window
            window.close_window(self.root)
        except OSError:
            pass
        if self.server is not None:
            self.server.should_exit = True
        for t in self.threads:
            t.join(timeout)

    # -- the morning run --
    def _schedule(self) -> None:
        from . import scheduler
        at = os.environ.get("DAILY_AT", "06:30")
        days = scheduler.parse_days(os.environ.get("DAILY_DAYS", "1-5"))
        scheduler.loop(self.root, at, days, run=self._job, stop=self._stop.is_set, say=self.say,
                       sleep=lambda s: self._stop.wait(s))

    def _job(self, kind: str) -> None:
        if kind == "daily" and paused(self.root):
            self.say("morning run skipped: paused")  # the scheduler counted it as started: no catch-up later
            return
        if self._run:
            self._run(kind)
        else:
            from . import scheduler
            scheduler.run_job(self.root, kind)

    def running(self) -> bool:
        """A morning run going now, from the timer, Run now, or a terminal."""
        return runlock.held(_data(self.root) / "daily" / ".lock") or bool(self._manual and self._manual.is_alive())

    def run_now(self) -> bool:
        """Starts the morning run now. False when one is already going."""
        if self.running():
            return False
        self._manual = threading.Thread(target=self._job_now, name="run-now", daemon=True)
        self._manual.start()
        return True

    def _job_now(self) -> None:
        if self._run:
            self._run("daily")
        else:
            from . import scheduler
            scheduler.run_job(self.root, "daily")

    # -- what the menu bar shows --
    def status(self) -> str:
        """working (a morning run is going), needs_you (setup not finished), or ready. Slow: call off the main thread."""
        if self.running():
            return "working"
        try:
            from . import config, setup
            s = config.load(str(self.root / "config.yaml"), allow_example=True)
            if s.raw.get("_from_example") or setup.status(s, os.environ)["left"]:
                return "needs_you"
        except (Exception, SystemExit):  # noqa: BLE001  a broken config is something for the person to look at
            return "needs_you"
        return "ready"

    def open_dashboard(self, path: str = "/") -> None:
        """The app's own window (autoapply/window.py), or the browser where there is none."""
        from . import window
        window.open_window(self.root, url(self.port, path))

    def open_in_browser(self, path: str = "/") -> None:
        webbrowser.open(url(self.port, path))

    def open_folder(self) -> None:
        import subprocess
        where = str(self.folder or self.root / "materials")
        if sys.platform == "darwin":
            subprocess.Popen(["open", where])
        elif sys.platform.startswith("win"):
            os.startfile(where)  # noqa: S606  (Windows only)
        else:
            subprocess.Popen(["xdg-open", where])


def quiet_children() -> None:
    """Windows: the tray app has no console, so every console program it starts (a step, the morning run, an agent,
    LibreOffice) would open a terminal window of its own. Starting them with CREATE_NO_WINDOW gives them a console
    nobody sees, which their own children then share. Only in the tray process, set once at start."""
    import subprocess
    flag = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    if getattr(subprocess.Popen, "_jsp_quiet", False):
        return
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        if not kwargs.get("creationflags"):
            kwargs["creationflags"] = flag
        original(self, *args, **kwargs)
    subprocess.Popen.__init__ = init
    subprocess.Popen._jsp_quiet = True


def _prepare(root: Path) -> Path | None:
    """The agent rules, the shim and the Documents links, on every launch (install and update). A failure here is
    logged and the app still opens: the dashboard says what's missing."""
    from . import daily, workfolder
    try:
        return workfolder.prepare(root, daily.self_command())
    except Exception as e:  # noqa: BLE001
        print(f"couldn't prepare the work folder: {e}", file=sys.stderr, flush=True)
        return None


def log_without_console(root: Path) -> Path | None:
    """A program built without a console (the Windows tray, jobsearchPal.exe) has no stdout or stderr: Python sets
    both to None, and uvicorn can't even configure its logging. Send both to data/app.log instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return None
    log = _data(root) / "app.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115  open for the life of the program
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f
    return log


def main(root: Path | None = None, tray: bool = True) -> int:
    root = Path(root or default_root())
    ensure_root(root)
    log_without_console(root)
    with runlock.hold(lock_path(root)) as first:
        if not first:  # already running: show it and leave
            port = stored_port(root) or DEFAULT_PORT
            if tray:
                from . import window
                window.open_window(root, url(port))
            print(f"{NAME} is already running: {url(port)}", flush=True)
            return 0
        from . import agentbins
        agentbins.app_env(root)  # its own tools on PATH, the agents' own config folders, no self-updating CLIs
        if sys.platform.startswith("win") and tray:
            quiet_children()
        port = pick_port(root)
        launcher = Launcher(root, port, folder=_prepare(root))
        launcher.start()
        if not launcher.wait_until_serving():
            launcher.stop()
            print("The dashboard didn't start. See data/cron.log and the terminal output.", file=sys.stderr)
            return 1
        # rewritten on every launch so a moved app keeps starting; only while the person wants it
        want = app_settings(root).get("login", True)
        msg = set_login_item(want, bundle_path()) if bundle_path() else None
        if tray and sys.platform == "darwin":
            from . import tray as tray_mod
            tray_mod.run(launcher, note=msg)
        elif tray and sys.platform.startswith("win"):
            from . import tray_win
            tray_win.run(launcher, note=msg)
        else:
            print(f"{NAME} is running: {url(port)} (Ctrl+C to quit)", flush=True)
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                pass
        launcher.stop()
    return 0

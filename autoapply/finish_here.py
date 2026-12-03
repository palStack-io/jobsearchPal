"""Finish it here: the form is filled in a browser on your server (the browser box), and you finish it from the job page.
On the person's own computer (the desktop app, `finish.local`), the same session opens the form in a Chrome, Edge or
Chromium window on their screen instead, with its own jobsearchPal profile (so a site's sign-in is kept between forms).

One session at a time. A worker thread owns Playwright (its sync API is single-threaded): it connects to the box over
the DevTools protocol, runs the same filler `autoapply-finish` runs, and watches for the site's confirmation page.
Paste and Close are queued and run by that thread on its next poll. A session ends when you press Done, after
IDLE_S without input from the viewer, AFTER_SENT_S after the confirmation, or when the browser goes away. It never
presses Submit.
"""
from __future__ import annotations

import os
import queue
import sys
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

IDLE_S = 20 * 60
CODE_POLL_S = 5  # how often the connected inboxes are read for the job site's code while a form is open
AFTER_SENT_S = 3 * 60
LOCAL_IDLE_S = 3 * 60 * 60  # own screen: the window is closed by the person; this only ends a forgotten one
LIVE = ("starting", "filling", "ready", "sent")
LOST = "We lost the browser. Try again in a moment."
PROFILE_BUSY = ("The jobsearchPal browser window is already open from an earlier form. Close that window, then try "
                "again.")
NO_BROWSER = "No Chrome, Edge or Chromium was found on this computer. Install Google Chrome, then try again."
CHANNELS = ("chrome", "msedge", None)  # None: Playwright's own Chromium
NAMES = {"chrome": "Chrome", "msedge": "Edge", None: "Chromium"}
VERSION_FILE = "file:///etc/jobsearchpal-finish-version"


@dataclass
class Box:
    host: str
    cdp_port: int = 9222
    vnc_port: int = 5900


@dataclass
class Local:
    """The person's own screen: a persistent jobsearchPal browser profile under the data folder."""
    profile_dir: Path


def local_from(settings) -> Local | None:
    """Finish it here on this computer (the desktop app), or None. Off on the public demo and on a server."""
    if os.environ.get("AUTOAPPLY_DEMO"):
        return None
    env = os.environ.get("AUTOAPPLY_FINISH_LOCAL", "").strip().lower()
    on = env in ("1", "true", "yes", "on") if env else bool(((settings.raw or {}).get("finish") or {}).get("local"))
    return Local(Path(settings.data_dir) / "browser-profile") if on else None


def _installed() -> list[str | None]:
    """Which of CHANNELS look installed here, in order. Playwright's own Chromium is always offered last."""
    found: list[str | None] = []
    if sys.platform == "darwin":
        apps = {"chrome": "Google Chrome.app", "msedge": "Microsoft Edge.app"}
        for ch, app in apps.items():
            if any((d / app).exists() for d in (Path("/Applications"), Path.home() / "Applications")):
                found.append(ch)
    elif os.name == "nt":
        rel = {"chrome": r"Google\Chrome\Application\chrome.exe", "msedge": r"Microsoft\Edge\Application\msedge.exe"}
        for ch, r in rel.items():
            if any(os.environ.get(v) and (Path(os.environ[v]) / r).exists()
                   for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")):
                found.append(ch)
    else:
        import shutil
        if shutil.which("google-chrome") or shutil.which("google-chrome-stable"):
            found.append("chrome")
        if shutil.which("microsoft-edge") or shutil.which("microsoft-edge-stable"):
            found.append("msedge")
    return [*found, None]


_HEALTH: dict = {"at": 0.0, "value": None}
HEALTH_TTL_S = 300


def local_health() -> dict:
    """For the job page: can a window open here? Chrome or Edge installed, or Playwright's Chromium downloaded.
    Kept for HEALTH_TTL_S: the Chromium check starts Playwright, too slow for every page view."""
    now = time.monotonic()
    if _HEALTH["value"] is None or now - _HEALTH["at"] > HEALTH_TTL_S:
        _HEALTH.update(at=now, value=_local_health())
    return dict(_HEALTH["value"])


def _local_health() -> dict:
    chans = _installed()
    if len(chans) > 1:
        return {"ok": True, "version": "", "error": "", "browser": NAMES[chans[0]]}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ok = Path(p.chromium.executable_path).exists()
    except Exception:
        ok = False
    return {"ok": ok, "version": "", "error": "" if ok else NO_BROWSER, "browser": "Chromium" if ok else ""}


class ProfileBusy(RuntimeError):
    pass


def launch_local(p, local: Local, channels=None):
    """A headed persistent context on the person's screen: Chrome, then Edge, then Playwright's Chromium.
    Returns (context, browser name). ProfileBusy when the profile is open in another window."""
    local.profile_dir.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for ch in (channels if channels is not None else _installed()):
        try:
            kw = {"channel": ch} if ch else {}
            return p.chromium.launch_persistent_context(str(local.profile_dir), headless=False, viewport=None,
                                                        accept_downloads=False, **kw), NAMES[ch]
        except Exception as e:
            msg = str(e)
            if "ProcessSingleton" in msg or "already in use" in msg or "SingletonLock" in msg:
                raise ProfileBusy(msg) from e
            last = e
    raise RuntimeError(f"no browser opened: {last}")


def box_from(settings) -> Box | None:
    """The configured box, or None when Finish here is off (and always on the public demo)."""
    if os.environ.get("AUTOAPPLY_DEMO"):
        return None
    f = (settings.raw or {}).get("finish") or {}
    if not f.get("on_server"):
        return None
    return Box(str(f.get("host") or "127.0.0.1"), int(f.get("cdp_port") or 9222), int(f.get("vnc_port") or 5900))


def cdp_url(box: Box) -> str:
    # Chromium refuses a Host header that is a name other than localhost, so a Docker service name goes in as its IP.
    return f"http://{socket.gethostbyname(box.host)}:{box.cdp_port}"


def health(box: Box, timeout: float = 2.0, with_version: bool = True) -> dict:
    try:
        r = httpx.get(f"{cdp_url(box)}/json/version", timeout=timeout)
        r.raise_for_status()
    except (httpx.HTTPError, OSError) as e:
        return {"ok": False, "version": "", "error": str(e) or type(e).__name__}
    version = ""
    if with_version:
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as p:
                b = p.chromium.connect_over_cdp(cdp_url(box), timeout=timeout * 1000)
                ctx = b.new_context()
                try:
                    page = ctx.new_page()
                    page.goto(VERSION_FILE, timeout=timeout * 1000)
                    version = page.inner_text("body").strip()
                except Exception:
                    version = ""  # a plain Chromium, not the box
                finally:
                    ctx.close()
                    b.close()
        except Exception as e:
            return {"ok": False, "version": "", "error": str(e).splitlines()[0]}
    return {"ok": True, "version": version, "error": ""}


class Sessions:
    def __init__(self, box: Box | None, local: Local | None = None):
        self.box = box
        self.local = local if box is None else None  # the browser box wins when both are set
        self._lock = threading.Lock()
        self._cmds: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._st = {"job_id": "", "state": "closed", "unanswered": [], "error": "", "started_at": 0.0, "last_input": 0.0,
                    "code": None, "inbox": False, "local": self.local is not None, "browser": ""}

    def status(self) -> dict:
        with self._lock:
            return {**self._st, "unanswered": list(self._st["unanswered"])}

    def _set(self, **kw):
        with self._lock:
            self._st.update(kw)

    def start(self, job_id: str, plan: dict, profile: dict, mark_sent, watcher=None) -> dict:
        """Open the form in the box and fill it. watcher (codes.Watcher, or None without an inbox) is read every
        CODE_POLL_S while the session lives, so the job site's emailed code shows beside the form."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and self._st["state"] in LIVE:
                return {"busy": self._st["job_id"]}
            now = time.time()
            self._cmds = queue.Queue()
            self._st = {"job_id": job_id, "state": "starting", "unanswered": [], "error": "", "started_at": now,
                        "last_input": now, "code": None, "inbox": watcher is not None, "local": self.local is not None,
                        "browser": ""}
            done = threading.Event()  # set when this session's run thread ends, however it ends
            self._thread = threading.Thread(target=self._run_then_done, args=(job_id, plan, profile, mark_sent,
                                                                              self._cmds, done),
                                            daemon=True, name=f"finish-here {job_id}")
            self._thread.start()
            if watcher is not None:
                threading.Thread(target=self._watch_codes, args=(job_id, watcher, done), daemon=True,
                                 name=f"finish-here codes {job_id}").start()
        return {"started": True}

    def _run_then_done(self, job_id, plan, profile, mark_sent, cmds, done: threading.Event):
        try:
            self._run(job_id, plan, profile, mark_sent, cmds)
        finally:
            done.set()

    def _watch_codes(self, job_id: str, watcher, done: threading.Event):
        """Reads the inboxes while this session's run thread lives (Done, idle, sent, error or browser gone all end
        it); the code lives in memory only and goes with the session."""
        try:
            while not done.is_set():
                if self.status()["job_id"] != job_id:
                    break  # a session for another job took over
                found = watcher.poll()
                if found:
                    with self._lock:
                        if self._st["job_id"] == job_id and self._st["state"] in LIVE:
                            self._st["code"] = {k: found[k] for k in ("code", "from", "at")}
                done.wait(CODE_POLL_S)
        except Exception:
            pass
        finally:
            try:
                watcher.stop()
            except Exception:
                pass
            with self._lock:
                if self._st["job_id"] == job_id:
                    self._st["code"] = None

    def touch(self):
        self._set(last_input=time.time())

    def paste(self, text: str) -> bool:
        if self.status()["state"] not in ("ready", "sent") or not text:
            return False
        self._cmds.put(("paste", text))
        self.touch()
        return True

    def close(self) -> None:
        self._cmds.put(("close", None))

    def _run(self, job_id, plan, profile, mark_sent, cmds: queue.Queue):
        from playwright.sync_api import sync_playwright
        from .fillers.base import confirmation_shot, handoff
        sent_at = [0.0]
        page_ref = []
        ended = [""]

        def on_page(page, report):
            if report.closed:  # the company took the posting down: say so, and nothing to finish
                ended[0] = "posting"
                self._set(state="error", error=report.errors[0]["error"], gone=True)
                return
            page_ref.append(page)
            page.bring_to_front()
            self._set(state="ready", unanswered=[u["label"] for u in report.unanswered], last_input=time.time())  # idle counts from here

        def on_sent(confirmation: str):
            mark_sent(job_id, confirmation, confirmation_shot(page_ref[0] if page_ref else None))
            sent_at[0] = time.time()
            self._set(state="sent")

        def tick() -> bool:
            while True:
                try:
                    kind, arg = cmds.get_nowait()
                except queue.Empty:
                    break
                if kind == "close":
                    ended[0] = "closed"
                    return False
                if kind == "paste" and page_ref:
                    page_ref[0].keyboard.insert_text(arg)
            now = time.time()
            if now - self.status()["last_input"] > (LOCAL_IDLE_S if self.local else IDLE_S):
                ended[0] = "closed"
                return False
            if sent_at[0] and now - sent_at[0] > AFTER_SENT_S:
                return False
            if page_ref and page_ref[0].is_closed():
                ended[0] = "closed"
                return False
            return True

        try:
            with sync_playwright() as p:
                if self.local:
                    try:
                        ctx, name = launch_local(p, self.local)
                    except ProfileBusy:
                        self._set(state="error", error=PROFILE_BUSY)
                        return
                    except Exception:
                        self._set(state="error", error=NO_BROWSER)
                        return
                    self._set(state="filling", browser=name)
                    try:
                        handoff(plan, profile, context=ctx, on_page=on_page, on_sent=on_sent, tick=tick)
                    finally:
                        try:
                            ctx.close()  # the jobsearchPal window: its profile (and any site sign-in) is kept on disk
                        except Exception:
                            pass
                    connected = True  # a closed window ends the watch through page.is_closed()
                else:
                    browser = p.chromium.connect_over_cdp(cdp_url(self.box), timeout=15000)
                    self._set(state="filling")
                    try:
                        handoff(plan, profile, browser=browser, on_page=on_page, on_sent=on_sent, tick=tick)
                    finally:
                        try:
                            browser.close()  # a CDP connection: this disconnects, the box's browser keeps running
                        except Exception:
                            pass
                    connected = browser.is_connected()
            if ended[0] == "posting":
                return  # state is already the closed-posting error
            if not page_ref:
                raise RuntimeError("the form never opened")
            if not connected and not ended[0] and not sent_at[0]:
                raise RuntimeError("disconnected")
            self._set(state="sent" if sent_at[0] and not ended[0] else "closed")
        except Exception:
            self._set(state="error", error=LOST)

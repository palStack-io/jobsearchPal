"""The desktop app's launcher (autoapply/app.py): one app at a time, a stored port, pause, the login item, and the
dashboard and scheduler started and stopped from threads. No menu bar here: tray.py is a thin layer over this."""
import socket
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from autoapply import app, cli, runlock
from autoapply import scheduler as sch


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "jobsearchPal"
    app.ensure_root(r)
    return r


def _taken():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    return s, s.getsockname()[1]


# ---------- the folder ----------

def test_first_launch_makes_the_folder_with_the_example_config(root):
    assert (root / "materials").is_dir() and (root / "data").is_dir()
    assert (root / "config.example.yaml").read_text().strip()
    assert not (root / "config.yaml").exists()



# ---------- the port ----------

def test_port_is_picked_once_and_kept(root):
    s, busy = _taken()
    try:
        p = app.pick_port(root, preferred=busy)
        assert p != busy and app.stored_port(root) == p
    finally:
        s.close()
    assert app.pick_port(root, preferred=busy) == p  # stored and still free: the same one, so bookmarks keep working


def test_a_stored_port_taken_by_something_else_moves(root):
    s, busy = _taken()
    try:
        app.save_app_settings(root, port=busy, login=False)
        p = app.pick_port(root, preferred=busy)
        assert p != busy and app.stored_port(root) == p
        assert app.app_settings(root)["login"] is False  # the person's other choices survive
    finally:
        s.close()


# ---------- pause ----------

def test_paused_skips_the_morning_run_only(root):
    ran = []
    la = app.Launcher(root, 0, run=ran.append, say=lambda s: None)
    app.set_paused(root, True)
    la._job("daily")
    la._job("evening")
    assert ran == ["evening"]
    app.set_paused(root, False)
    la._job("daily")
    assert ran == ["evening", "daily"]


def test_unpausing_does_not_start_the_missed_run(root):
    """Paused through Monday's 6:30, resumed at 8:00: no catch-up then; the next run is Tuesday's."""
    t = {"now": datetime(2026, 12, 7, 6, 0)}
    ran = []
    la = app.Launcher(root, 0, run=lambda kind: ran.append((kind, t["now"])), say=lambda s: None)
    app.set_paused(root, True)

    def sleep(s):
        t["now"] += timedelta(seconds=s)
        if t["now"] >= datetime(2026, 12, 7, 8, 0) and app.paused(root):
            app.set_paused(root, False)  # resumed from the menu after the run time

    sch.loop(root, "06:30", {0, 1, 2, 3, 4}, now=lambda: t["now"], sleep=sleep, run=la._job,
             stop=lambda: len(ran) >= 1, say=lambda s: None)
    assert ran == [("daily", datetime(2026, 12, 8, 6, 30))]


# ---------- run now ----------

def test_run_now_once_at_a_time(root):
    import threading
    gate = threading.Event()
    ran = []
    la = app.Launcher(root, 0, run=lambda kind: (ran.append(kind), gate.wait(5)), say=lambda s: None)
    assert la.run_now() is True
    assert la.running() and la.run_now() is False
    gate.set()
    la._manual.join(5)
    assert ran == ["daily"] and not la.running()


def test_a_run_from_elsewhere_counts_as_running(root):
    la = app.Launcher(root, 0, run=lambda kind: None, say=lambda s: None)
    with runlock.hold(root / "data" / "daily" / ".lock") as got:
        assert got and la.running() and la.run_now() is False and la.status() == "working"


def test_a_fresh_folder_needs_you(root):
    assert app.Launcher(root, 0, say=lambda s: None).status() == "needs_you"


# ---------- the login item (Mac) ----------

def test_bundle_path_from_the_executable():
    assert app.bundle_path("/Applications/jobsearchPal.app/Contents/MacOS/jobsearchPal", platform="darwin") == Path("/Applications/jobsearchPal.app")
    assert app.bundle_path("/usr/local/bin/python3", platform="darwin") is None


@pytest.mark.skipif(sys.platform.startswith("win"), reason="the Mac login item (Windows: test_app_windows.py)")
def test_login_item_opens_the_app_where_it_is(tmp_path):
    b = Path("/Applications/jobsearchPal.app")
    assert app.set_login_item(True, b, home=tmp_path) is None
    text = app.login_item_file(tmp_path).read_text()
    assert "<string>/Applications/jobsearchPal.app</string>" in text and "RunAtLoad" in text
    assert app.login_item_on(tmp_path)
    assert app.set_login_item(True, Path("/Users/jo/Apps/jobsearchPal.app"), home=tmp_path) is None
    assert "/Users/jo/Apps/jobsearchPal.app" in app.login_item_file(tmp_path).read_text()  # moved: rewritten
    app.set_login_item(False, b, home=tmp_path)
    assert not app.login_item_on(tmp_path)


@pytest.mark.skipif(sys.platform.startswith("win"), reason="the Mac login item (Windows: test_app_windows.py)")
@pytest.mark.parametrize("where", ["/private/var/folders/x/T/AppTranslocation/ABC/d/jobsearchPal.app",
                                   "/Volumes/jobsearchPal/jobsearchPal.app"])
def test_no_login_item_from_a_temporary_place(tmp_path, where):
    msg = app.set_login_item(True, Path(where), home=tmp_path)
    assert "Applications folder" in msg and not app.login_item_on(tmp_path)


@pytest.mark.skipif(sys.platform.startswith("win"), reason="the Mac login item (Windows: test_app_windows.py)")
def test_login_item_path_is_escaped(tmp_path):
    app.set_login_item(True, Path("/Users/a&b/jobsearchPal.app"), home=tmp_path)
    assert "/Users/a&amp;b/jobsearchPal.app" in app.login_item_file(tmp_path).read_text()


# ---------- one app at a time ----------

def test_a_second_launch_opens_the_first_and_leaves(root, monkeypatch):
    from autoapply import window
    opened = []
    monkeypatch.setattr(window, "open_window", lambda r, u: opened.append((r, u)))
    app.save_app_settings(root, port=8799)
    with runlock.hold(app.lock_path(root)) as got:
        assert got
        assert app.main(root, tray=False) == 0  # a server or the smoke check: nothing opens
        assert opened == []
        assert app.main(root) == 0  # the app opened again: its window comes up
    assert opened == [(root, "http://127.0.0.1:8799/")]


# ---------- the real dashboard and scheduler, in threads ----------

def test_dashboard_and_scheduler_start_and_stop(root, monkeypatch):
    monkeypatch.setenv("DAILY_AT", "06:30")
    port = app.pick_port(root, preferred=18787)
    la = app.Launcher(root, port, run=lambda kind: None, say=lambda s: None)
    la.start()
    try:
        assert la.wait_until_serving()
        r = httpx.get(app.url(port, "/login"), timeout=10)
        assert r.status_code == 303 and r.headers["location"].startswith("/account")  # a fresh folder: make your account first
    finally:
        t0 = time.monotonic()
        la.stop()
    assert time.monotonic() - t0 < 10 and not any(t.is_alive() for t in la.threads)
    assert app.port_free(port)


# ---------- how the app is started ----------

def test_frozen_app_with_no_arguments_starts_the_app(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["jobsearchPal"])
    monkeypatch.setattr(app, "main", lambda root=None, tray=True: calls.append((root, tray)) or 0)
    assert cli.main() == 0 and calls == [(None, True)]


def test_frozen_app_running_a_step_never_starts_a_second_app(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["jobsearchPal", "--config", str(tmp_path / "config.yaml"), "daily"])
    monkeypatch.setattr(app, "main", lambda *a, **k: pytest.fail("the morning run must not open the app"))
    from autoapply import daily
    monkeypatch.setattr(daily, "run", lambda root: 0)
    assert cli.main() == 0


def test_app_command_takes_a_folder(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(app, "main", lambda root=None, tray=True: calls.append((root, tray)) or 0)
    cli.main(["app", "--folder", str(tmp_path), "--no-tray"])
    assert calls == [(tmp_path, False)]

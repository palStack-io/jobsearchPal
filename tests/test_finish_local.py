"""Finish it here on the person's own computer (desktop app plan 2.1): the form opens in a Chrome, Edge or Chromium
window on their screen, with a persistent jobsearchPal profile. Playwright's headless Chromium stands in for the
window here."""
import sys
import time

import pytest

from autoapply import finish_here
from autoapply.config import Settings
from autoapply.finish_here import Local, Sessions

from test_fillers import PROFILE, base_url, pdfs  # noqa: F401  (fixtures)


def _settings(tmp_path, finish=None):
    raw = {"data_dir": str(tmp_path / "data")}
    if finish is not None:
        raw["finish"] = finish
    return Settings(root=tmp_path, raw=raw, profile={})


def test_local_is_off_unless_asked(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_FINISH_LOCAL", raising=False)
    monkeypatch.delenv("AUTOAPPLY_DEMO", raising=False)
    assert finish_here.local_from(_settings(tmp_path)) is None
    on = finish_here.local_from(_settings(tmp_path, {"local": True}))
    assert on == Local(tmp_path / "data" / "browser-profile")
    monkeypatch.setenv("AUTOAPPLY_FINISH_LOCAL", "1")
    assert finish_here.local_from(_settings(tmp_path)) is not None
    monkeypatch.setenv("AUTOAPPLY_FINISH_LOCAL", "0")
    assert finish_here.local_from(_settings(tmp_path, {"local": True})) is None
    monkeypatch.setenv("AUTOAPPLY_FINISH_LOCAL", "1")
    monkeypatch.setenv("AUTOAPPLY_DEMO", "1")
    assert finish_here.local_from(_settings(tmp_path)) is None  # never on the public demo


class _FakeChromium:
    def __init__(self, fail: dict):
        self.fail, self.tried = fail, []

    def launch_persistent_context(self, user_data_dir, **kw):
        ch = kw.get("channel")
        self.tried.append(ch)
        if ch in self.fail:
            raise Exception(self.fail[ch])
        return f"context via {ch}"


class _FakeP:
    def __init__(self, fail):
        self.chromium = _FakeChromium(fail)


def test_chrome_then_edge_then_chromium(tmp_path):
    p = _FakeP({"chrome": "Chromium distribution 'chrome' is not found"})
    ctx, name = finish_here.launch_local(p, Local(tmp_path / "prof"), channels=["chrome", "msedge", None])
    assert p.chromium.tried == ["chrome", "msedge"] and name == "Edge" and ctx == "context via msedge"
    p = _FakeP({"chrome": "not found", "msedge": "not found"})
    assert finish_here.launch_local(p, Local(tmp_path / "prof"), channels=["chrome", "msedge", None])[1] == "Chromium"
    assert (tmp_path / "prof").is_dir()


def test_a_profile_in_use_says_so(tmp_path):
    p = _FakeP({"chrome": "Failed to create a ProcessSingleton for your profile directory"})
    with pytest.raises(finish_here.ProfileBusy):
        finish_here.launch_local(p, Local(tmp_path / "prof"), channels=["chrome", None])
    assert p.chromium.tried == ["chrome"]  # not opened in another browser behind its back


def test_chromium_is_always_the_last_choice():
    assert finish_here._installed()[-1] is None


# ---- real sessions, with Playwright's headless Chromium as the window ----------------------------------------------

@pytest.fixture
def headless_window(monkeypatch):
    def launch(p, local, channels=None):
        local.profile_dir.mkdir(parents=True, exist_ok=True)
        args = ["--no-sandbox"] if sys.platform.startswith("linux") else []
        return p.chromium.launch_persistent_context(str(local.profile_dir), headless=True, args=args), "Chrome"
    monkeypatch.setattr(finish_here, "launch_local", launch)


def _wait(s, states, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        st = s.status()
        if st["state"] in states:
            return st
        time.sleep(0.2)
    raise AssertionError(f"still {s.status()}")


def _plan(base_url, pdfs):
    return {"url": f"{base_url}/gh/", "ats": "greenhouse", "files": pdfs}


def test_fills_in_the_window_and_keeps_the_profile(tmp_path, base_url, pdfs, headless_window):
    s = Sessions(None, Local(tmp_path / "prof"))
    assert s.status()["local"] is True
    s.start("job:1", _plan(base_url, pdfs), PROFILE, mark_sent=lambda j, c, shot=None: {})
    st = _wait(s, {"ready"})
    assert st["browser"] == "Chrome" and st["local"] is True
    s.close()
    assert _wait(s, {"closed"})["state"] == "closed"
    assert any((tmp_path / "prof").iterdir())  # the profile stays: a site's sign-in is there next time


def test_no_twenty_minute_close_on_your_own_screen(tmp_path, base_url, pdfs, headless_window, monkeypatch):
    monkeypatch.setattr(finish_here, "IDLE_S", 0.5)  # the browser box's limit: no live picture is watched here
    s = Sessions(None, Local(tmp_path / "prof"))
    s.start("job:1", _plan(base_url, pdfs), PROFILE, mark_sent=lambda j, c, shot=None: {})
    _wait(s, {"ready"})
    time.sleep(2.5)
    assert s.status()["state"] == "ready"
    s.close()
    _wait(s, {"closed"})


def test_closing_the_tab_ends_it(tmp_path, base_url, pdfs, monkeypatch):
    def launch(p, local, channels=None):
        args = ["--remote-debugging-port=0", *(["--no-sandbox"] if sys.platform.startswith("linux") else [])]
        return p.chromium.launch_persistent_context(str(local.profile_dir), headless=True, args=args), "Chrome"
    monkeypatch.setattr(finish_here, "launch_local", launch)
    s = Sessions(None, Local(tmp_path / "prof"))
    s.start("job:1", _plan(base_url, pdfs), PROFILE, mark_sent=lambda j, c, shot=None: {})
    _wait(s, {"ready"})
    port = int((tmp_path / "prof" / "DevToolsActivePort").read_text().split()[0])
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:  # the person, from outside: closes the form's tab
        b = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        [pg for c in b.contexts for pg in c.pages if "/gh/" in pg.url][0].close()
        b.close()
    assert _wait(s, {"closed"})["state"] == "closed"


def test_busy_profile_message(tmp_path, base_url, pdfs, monkeypatch):
    def busy(p, local, channels=None):
        raise finish_here.ProfileBusy("SingletonLock")
    monkeypatch.setattr(finish_here, "launch_local", busy)
    s = Sessions(None, Local(tmp_path / "prof"))
    s.start("job:1", _plan(base_url, pdfs), PROFILE, mark_sent=lambda j, c, shot=None: {})
    st = _wait(s, {"error"})
    assert st["error"] == finish_here.PROFILE_BUSY


def test_no_browser_message(tmp_path, base_url, pdfs, monkeypatch):
    def none(p, local, channels=None):
        raise RuntimeError("no browser opened")
    monkeypatch.setattr(finish_here, "launch_local", none)
    s = Sessions(None, Local(tmp_path / "prof"))
    s.start("job:1", _plan(base_url, pdfs), PROFILE, mark_sent=lambda j, c, shot=None: {})
    assert _wait(s, {"error"})["error"] == finish_here.NO_BROWSER


def test_the_box_wins_when_both_are_set(tmp_path):
    s = Sessions(finish_here.Box("127.0.0.1"), Local(tmp_path / "prof"))
    assert s.local is None and s.status()["local"] is False


def test_health_is_kept_between_page_views(monkeypatch):
    calls = []
    monkeypatch.setattr(finish_here, "_local_health", lambda: calls.append(1) or {"ok": True, "browser": "Chrome"})
    monkeypatch.setattr(finish_here, "_HEALTH", {"at": 0.0, "value": None})
    finish_here.local_health()
    finish_here.local_health()
    assert len(calls) == 1


def test_the_agent_may_not_touch_the_profile():
    import json
    from pathlib import Path
    root = Path(finish_here.__file__).resolve().parent.parent
    deny = json.loads((root / ".claude" / "settings.json").read_text())["permissions"]["deny"]
    assert "Read(data/browser-profile/**)" in deny and "Edit(data/browser-profile/**)" in deny
    assert "data/browser-profile/" in (root / "AGENTS.md").read_text()

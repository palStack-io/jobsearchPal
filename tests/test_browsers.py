"""The headless browser: Playwright's Chromium when downloaded, else the installed Chrome, then Edge (desktop app
plan 2.2). A fake Playwright records what was tried."""
import pytest

from autoapply import browsers

MISSING = "BrowserType.launch: Executable doesn't exist at /ms-playwright/chromium-1234/chrome"


class _Chromium:
    def __init__(self, fail):
        self.fail, self.tried = fail, []

    def launch(self, **kw):
        key = kw.get("channel") or ("exe" if kw.get("executable_path") else "bundled")
        self.tried.append(key)
        if key in self.fail:
            raise Exception(self.fail[key])
        return f"browser:{key}"


class _P:
    def __init__(self, fail=None):
        self.chromium = _Chromium(fail or {})


@pytest.fixture(autouse=True)
def _no_named(monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_CHROMIUM", raising=False)


def test_downloaded_chromium_first():
    p = _P()
    assert browsers.launch(p) == "browser:bundled" and p.chromium.tried == ["bundled"]


def test_named_chromium_only(monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_CHROMIUM", "/usr/bin/chromium")
    p = _P()
    assert browsers.launch(p) == "browser:exe" and p.chromium.tried == ["exe"]


def test_installed_chrome_then_edge_when_none_is_downloaded():
    p = _P({"bundled": MISSING})
    assert browsers.launch(p) == "browser:chrome"
    p = _P({"bundled": MISSING, "chrome": "Chromium distribution 'chrome' is not found at /Applications/Google Chrome.app"})
    assert browsers.launch(p) == "browser:msedge" and p.chromium.tried == ["bundled", "chrome", "msedge"]


def test_nothing_at_all_says_the_first_reason():
    p = _P({"bundled": MISSING, "chrome": "is not found", "msedge": "is not found"})
    with pytest.raises(Exception, match="Executable doesn't exist"):
        browsers.launch(p)


def test_a_real_crash_is_not_hidden_by_a_fallback():
    p = _P({"bundled": "Target page, context or browser has been closed"})
    with pytest.raises(Exception, match="has been closed"):
        browsers.launch(p)
    assert p.chromium.tried == ["bundled"]


def test_every_headless_launch_goes_through_it():
    from pathlib import Path
    pkg = Path(browsers.__file__).parent
    for f in ("careers.py", "fillers/base.py"):
        src = (pkg / f).read_text()
        assert "launch(p, headless=" in src
    assert "chromium.launch(headless=headless, executable_path" not in (pkg / "fillers/base.py").read_text()

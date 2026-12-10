"""The desktop app's own window (autoapply/window.py, Phase 4.3), with fakes: one window at a time, the hand-over of a
page, closing with the app, where links go, and the browser when there is no web view. The real window is opened by
the smoke checks (`autoapply window --check`) on the Mac and Windows runners."""
import subprocess
import sys
import threading
import types

import pytest

from autoapply import app, runlock, window


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "jöb root"
    app.ensure_root(r)
    return r


# ---------- opening it ----------

def test_opens_its_own_window_as_a_separate_program(root, monkeypatch):
    started = []
    monkeypatch.setattr(window, "available", lambda: True)
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: started.append((cmd, k)))
    window.open_window(root, "http://127.0.0.1:8787/")
    cmd, kw = started[0]
    assert cmd[-5:] == ["window", "--root", str(root), "--url", "http://127.0.0.1:8787/"]
    assert kw["stdout"] == subprocess.DEVNULL


def test_no_web_view_means_the_browser(root, monkeypatch):
    opened = []
    monkeypatch.setattr(window, "available", lambda: False)
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("no window program without pywebview"))
    window.open_window(root, "http://127.0.0.1:8787/")
    assert opened == ["http://127.0.0.1:8787/"]


def test_the_launcher_opens_the_window_and_the_browser_on_request(root, monkeypatch):
    seen = []
    monkeypatch.setattr(window, "open_window", lambda r, u: seen.append(("window", u)))
    monkeypatch.setattr(app.webbrowser, "open", lambda u: seen.append(("browser", u)))
    la = app.Launcher(root, 8787)
    la.open_dashboard("/today")
    la.open_in_browser()
    assert seen == [("window", "http://127.0.0.1:8787/today"), ("browser", "http://127.0.0.1:8787/")]


# ---------- one window at a time ----------

def test_a_second_window_hands_its_page_to_the_open_one(root, monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", None)  # importing it would fail: it must not get that far
    with runlock.hold(window.lock_path(root)) as got:
        assert got
        assert window.main(root, "http://127.0.0.1:8787/job/7") == 0
    assert window.show_path(root).read_text() == "http://127.0.0.1:8787/job/7"


def test_without_pywebview_the_window_program_opens_the_browser(root, monkeypatch):
    opened = []
    monkeypatch.setitem(sys.modules, "webview", None)
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    assert window.main(root, "http://127.0.0.1:8787/") == 0
    assert opened == ["http://127.0.0.1:8787/"]


def test_quitting_the_app_closes_an_open_window_only(root):
    window.close_window(root)  # no window open: nothing to ask
    assert not window.show_path(root).exists()
    with runlock.hold(window.lock_path(root)):
        done = threading.Event()
        threading.Thread(target=lambda: (window.close_window(root), done.set())).start()
        assert done.wait(5)
    assert window.show_path(root).read_text() == "quit"


class FakeWindow:
    def __init__(self, url):
        self.url, self.calls, self.on_top = url, [], False

    def get_current_url(self):
        return self.url

    def load_url(self, u):
        self.calls.append(("load", u))
        self.url = u

    def restore(self):
        self.calls.append("restore")

    def show(self):
        self.calls.append("show")

    def destroy(self):
        self.calls.append("destroy")


def _watch(root, w, monkeypatch, note, windows=()):
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(windows=list(windows) or [w]))
    monkeypatch.setattr(sys, "platform", "win32")
    stop = threading.Event()
    t = threading.Thread(target=window._watch_requests, args=(root, w, stop))
    t.start()
    window.show_path(root).write_text(note)
    for _ in range(50):
        if not window.show_path(root).exists():
            break
        threading.Event().wait(0.1)
    threading.Event().wait(0.2)
    stop.set()
    t.join(5)


def test_the_open_window_loads_the_page_asked_for_and_comes_forward(root, monkeypatch):
    w = FakeWindow("http://127.0.0.1:8787/")
    _watch(root, w, monkeypatch, "http://127.0.0.1:8787/job/7")
    assert w.calls[:3] == [("load", "http://127.0.0.1:8787/job/7"), "restore", "show"]


def test_the_open_window_never_loads_another_site(root, monkeypatch):
    w = FakeWindow("http://127.0.0.1:8787/")
    _watch(root, w, monkeypatch, "https://example.com/")
    assert ("load", "https://example.com/") not in w.calls and "show" in w.calls


def test_a_quit_note_closes_every_window(root, monkeypatch):
    w, notes = FakeWindow("http://127.0.0.1:8787/"), FakeWindow("http://127.0.0.1:8787/notes/7")
    _watch(root, w, monkeypatch, "quit", windows=[w, notes])
    assert w.calls == ["destroy"] and notes.calls == ["destroy"]


# ---------- links ----------

def test_links_to_other_sites_go_to_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    api = window.Api("http://127.0.0.1:8787/")
    api.open_external("https://jobs.example.com/apply?a=1&b=2")
    api.open_external("mailto:someone@example.com")
    api.open_external("file:///etc/passwd")  # the page can't open files or programs through this
    api.open_external("javascript:alert(1)")
    assert opened == ["https://jobs.example.com/apply?a=1&b=2", "mailto:someone@example.com"]


def test_only_the_dashboards_own_pages_get_an_app_window(monkeypatch):
    made, opened = [], []

    class Ev:
        def __iadd__(self, f):
            return self

    fake = types.SimpleNamespace(create_window=lambda *a, **k: made.append((a, k)) or types.SimpleNamespace(
        events=types.SimpleNamespace(loaded=Ev())))
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    api = window.Api("http://127.0.0.1:8787/")
    api.open_window("http://127.0.0.1:8787/notes/7")
    api.open_window("http://127.0.0.1:9999/elsewhere")  # another port is another site
    assert [a[1] for a, _ in made] == ["http://127.0.0.1:8787/notes/7"]
    assert opened == ["http://127.0.0.1:9999/elsewhere"]


def test_same_site():
    assert window.same_site("http://127.0.0.1:8787/a", "http://127.0.0.1:8787/b?c=1")
    assert not window.same_site("http://127.0.0.1:8787/", "http://127.0.0.1:8788/")
    assert not window.same_site("http://127.0.0.1:8787/", "https://127.0.0.1:8787/")


def test_the_link_script_routes_by_origin_and_keeps_downloads():
    js = window.LINKS_JS
    assert "addEventListener('click'" in js and ", true);" in js  # capture phase
    assert "hasAttribute('download')" in js and "open_external" in js and "open_window" in js
    assert "window.open = function" in js


def test_the_cli_has_the_window_command(monkeypatch, root):
    from autoapply import cli
    seen = []
    monkeypatch.setattr(window, "main", lambda r, u, check=False: seen.append((r, u, check)) or 0)
    assert cli.main(["window", "--root", str(root), "--url", "http://127.0.0.1:8787/", "--check"]) == 0
    assert seen == [(root, "http://127.0.0.1:8787/", True)]

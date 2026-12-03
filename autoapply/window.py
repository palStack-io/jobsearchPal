"""The desktop app's own window (Phase 4.3): the dashboard in a window of its own instead of a browser tab.

pywebview shows the dashboard in the system's web view (WebKit on the Mac, WebView2 on Windows), so there is no
browser to install and nothing to rewrite. The window runs as its own process (`autoapply window`), started by the
menu bar or the tray: on the Mac the menu bar (rumps) and the window both need the main thread.

- One window at a time: the window holds data/window.lock. A second `autoapply window` leaves a note in
  data/window.show (the page to show) and exits; the open window comes to the front and loads it.
- Links: a job site, palstack.io or mailto opens in the person's own browser. The dashboard's own pages that open in a
  new tab (notes, files, proofs, screenshots) open in another app window, which already has the sign-in cookie.
  Downloads ("Download CSV", the resume files) are saved where the person picks.
- Closing the window closes only the window: the morning run carries on in the menu bar or the tray.
- No pywebview (a server, Linux, a checkout without the `app` extra) or no web view (an old Windows without WebView2):
  the dashboard opens in the browser, as before.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from . import runlock

TITLE = "jobsearchPal"
SIZE = (1280, 860)
MIN_SIZE = (900, 600)

# Run on every page load. Capture phase, so it decides before the page's own handlers and before the web view's
# "new window" rule (which would send the dashboard's own pages to a browser that isn't signed in).
LINKS_JS = r"""
(function () {
  if (window.__jspLinks) return;
  window.__jspLinks = true;
  var here = location.origin;
  function api() { return window.pywebview && window.pywebview.api; }
  function route(href, newTab) {
    var u;
    try { u = new URL(href, location.href); } catch (e) { return false; }
    if (u.protocol === 'javascript:') return false;
    if (u.origin !== here) { if (api()) { api().open_external(u.href); return true; } return false; }
    if (newTab) { if (api()) { api().open_window(u.href); return true; } return false; }
    return false;
  }
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button !== 0) return;
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || a.hasAttribute('download')) return;
    var newTab = a.target === '_blank' || e.metaKey || e.ctrlKey;
    if (route(a.href, newTab)) e.preventDefault();
  }, true);
  var open = window.open;
  window.open = function (href) {
    if (href && route(href, true)) return null;
    return open.apply(window, arguments);
  };
})();
"""


def available() -> bool:
    """Whether this install can show its own window (the desktop app always can; a server or a checkout may not)."""
    return importlib.util.find_spec("webview") is not None


def lock_path(root: Path) -> Path:
    return root / "data" / "window.lock"


def show_path(root: Path) -> Path:
    return root / "data" / "window.show"


def command(root: Path, url: str) -> list[str]:
    from . import daily
    return [*daily.self_command(), "window", "--root", str(root), "--url", url]


def open_window(root: Path, url: str) -> None:
    """Show the dashboard: in the app's window when it can, else in the browser. Returns at once."""
    if not available():
        webbrowser.open(url)
        return
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not sys.platform.startswith("win"):
        kw["start_new_session"] = True  # the window outlives a second launch that only asked for it
    try:
        subprocess.Popen(command(root, url), **kw)  # noqa: S603  our own program
    except OSError:
        webbrowser.open(url)


def close_window(root: Path) -> None:
    """Ask an open window to close (the app is quitting). Nothing happens when no window is open."""
    with runlock.hold(lock_path(root)) as free:
        if not free:
            show_path(root).write_text("quit")


def same_site(a: str, b: str) -> bool:
    x, y = urlsplit(a), urlsplit(b)
    return (x.scheme, x.hostname, x.port) == (y.scheme, y.hostname, y.port)


class Api:
    """What the page's link script may ask for. Nothing else is exposed to the page."""

    def __init__(self, home: str):
        self.home = home

    def open_external(self, href: str) -> None:
        if urlsplit(href).scheme in ("http", "https", "mailto"):
            webbrowser.open(href)

    def open_window(self, href: str) -> None:
        if not same_site(href, self.home):  # only the dashboard's own pages get an app window
            self.open_external(href)
            return
        import webview
        _add_window(webview.create_window(TITLE, href, js_api=self, width=1100, height=820, min_size=MIN_SIZE,
                                          text_select=True))


def _add_window(w) -> None:
    w.events.loaded += lambda: w.evaluate_js(LINKS_JS)


def _activate() -> None:
    """Make the app the active one on the Mac. macOS 14 and later decide cooperatively (NSApp.activate), and a
    process the person didn't just click may not be let in front; the window is still raised (see _bring_forward)."""
    if sys.platform != "darwin":
        return
    try:
        import AppKit
        if hasattr(AppKit.NSApp, "activate"):
            AppKit.NSApp.activate()
        else:
            AppKit.NSApp.activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001  the window is shown either way
        pass


def _bring_forward(w) -> None:
    w.restore()
    w.show()
    _activate()
    w.on_top = True  # raised over the other apps' windows for a moment, so it is seen even if it isn't let in front
    w.on_top = False


def _watch_requests(root: Path, w, stop: threading.Event) -> None:
    note = show_path(root)
    while not stop.wait(0.4):
        try:
            want = note.read_text().strip()
            note.unlink()
        except OSError:
            continue
        if want == "quit":  # the menu bar or tray quit: the dashboard behind the window is going away
            import webview
            for each in list(webview.windows):
                each.destroy()
            return
        if want and same_site(want, w.get_current_url() or want) and want != w.get_current_url():
            w.load_url(want)
        _bring_forward(w)


def _dock_icon() -> None:
    """The app is a menu bar app (LSUIElement); while its window is open it also shows in the Dock and app switcher."""
    if sys.platform != "darwin":
        return
    try:
        import AppKit
        AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    except Exception:  # noqa: BLE001
        pass


def main(root: Path, url: str, check: bool = False) -> int:
    """`autoapply window`: show the window until it is closed. With check, load the page, print its title and close
    (the smoke checks)."""
    root = Path(root)
    with runlock.hold(lock_path(root)) as first:
        if not first and not check:  # one window: hand the page to it
            show_path(root).parent.mkdir(parents=True, exist_ok=True)
            show_path(root).write_text(url)
            return 0
        try:
            import webview
        except ImportError:
            webbrowser.open(url)
            return 0
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # what the link script misses still leaves the app
        api = Api(url)
        w = webview.create_window(TITLE, url, js_api=api, width=SIZE[0], height=SIZE[1], min_size=MIN_SIZE,
                                  text_select=True, hidden=check)
        _add_window(w)
        stop = threading.Event()
        result: dict = {}

        def started():
            if check:
                import time
                w.events.loaded.wait(60)
                for _ in range(50):  # the link script goes in just after "loaded"
                    if w.evaluate_js("window.__jspLinks === true"):
                        result["links"] = True
                        break
                    time.sleep(0.2)
                result["title"] = w.evaluate_js("document.title")
                w.destroy()
                return
            _dock_icon()
            _bring_forward(w)
            threading.Thread(target=_watch_requests, args=(root, w, stop), name="window-requests", daemon=True).start()

        storage = root / "data" / "window"
        storage.mkdir(parents=True, exist_ok=True)
        try:
            webview.start(started, private_mode=False, storage_path=str(storage))
        except Exception as e:  # noqa: BLE001  no web view on this computer: the browser instead
            if check:
                print(f"no window: {e}", flush=True)
                return 1
            webbrowser.open(url)
            return 0
        finally:
            stop.set()
        if check:
            print(f"window: {result.get('title')!r} links={result.get('links')}", flush=True)
            return 0 if result.get("title") and result.get("links") else 1
        return 0

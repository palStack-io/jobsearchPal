"""Phone width in a real browser (polish pass, 2026-12-10): no page scrolls sideways at 390px. The native file picker
was wider than Welcome's card."""
import pytest

pytest.importorskip("playwright.sync_api")
from test_guide_browser import _page, browser, live  # noqa: E402,F401  (shared live server and browser fixtures)


@pytest.mark.parametrize("path", ["/welcome?step=1", "/situation", "/think", "/reflect", "/settings", "/letters"])
def test_no_sideways_scroll_at_390(live, browser, path):
    page = _page(live, browser, width=390, height=844, reduced=True)
    page.goto(live["url"] + path)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390

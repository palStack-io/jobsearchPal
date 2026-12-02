"""Spike (b): the smallest frozen app that drives a browser through Playwright (throwaway).
Prints the page title from the installed Chrome (or Edge), else Playwright's Chromium."""
import sys
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            b = p.chromium.launch(headless=True, **kw)
            break
        except Exception as e:
            print("no", kw or "bundled chromium", type(e).__name__, file=sys.stderr)
    else:
        sys.exit("no browser")
    pg = b.new_page()
    pg.set_content("<title>jobsearchPal spike ok</title>")
    print("TITLE", pg.title(), "VIA", b.browser_type.name, b.version)
    b.close()

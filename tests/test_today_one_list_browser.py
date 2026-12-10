"""Today's three and Ready for you are one card (2026-12-10, Harun: "merge them together"): no role shows twice, the
rest sits under "Also ready", and the page grid keeps no holes. Measured on the demo data (its coach picks two of the
shortlisted roles)."""
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from autoapply import auth, config, guide
from autoapply.db import DB
from autoapply.web import make_app
from test_guide_browser import browser  # noqa: F401 (fixture)

pw = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    import uvicorn
    root = tmp_path_factory.mktemp("demo")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "demo-data.py"), str(root)], check=True, capture_output=True)
    s = config.load(str(root / "config.yaml"), str(root / "profile.yaml"))
    db = DB(s.data_dir / "autoapply.db")
    guide.save(s.data_dir, {"seen": {"tour:today": "2026-12-01"}})
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(make_app(s, db), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield {"url": f"http://127.0.0.1:{port}", "s": s}
    server.should_exit = True
    t.join(5)


def _today(demo, browser, width=1440):
    ctx = browser.new_context(viewport={"width": width, "height": 1000})
    ctx.add_cookies([{"name": auth.COOKIE, "value": auth.make_cookie(auth.load(demo["s"].data_dir)), "url": demo["url"]}])
    page = ctx.new_page()
    page.goto(demo["url"] + "/")
    page.wait_for_timeout(400)
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); document.querySelectorAll('.pg-layer,.pg-card').forEach(e => e.remove())")
    return page


def test_no_role_shows_twice(demo, browser):
    page = _today(demo, browser)
    titles = page.evaluate("""() => [...document.querySelectorAll('.coach-card .yc-title, .ready .t')]
      .filter(e => e.offsetParent).map(e => e.innerText.trim())""")
    roles = [t for t in titles if " · " in t]
    assert roles and len(roles) == len(set(roles)), roles


def test_the_rest_sits_under_also_ready_in_the_same_card(demo, browser):
    page = _today(demo, browser)
    info = page.evaluate("""() => { const card = document.querySelector('.coach-card'); const h = card && card.querySelector('#ready-h');
      return {inCard: !!h, text: h ? h.innerText : '', loose: document.querySelectorAll('section.hero[aria-labelledby=ready-h]').length,
              rows: card ? card.querySelectorAll('.ready').length : 0} }""")
    assert info["inCard"] and info["text"].startswith("Also ready") and info["loose"] == 0 and info["rows"] >= 2, info


@pytest.mark.parametrize("width", [1440, 1024])
def test_the_page_grid_has_no_holes(demo, browser, width):
    page = _today(demo, browser, width)
    gaps = page.evaluate("""() => { const g = document.getElementById('today-grid'), gr = g.getBoundingClientRect();
      const mods = [...g.children].filter(m => m.offsetParent && m.getBoundingClientRect().height > 0);
      const rows = {}; for (const m of mods) { const r = m.getBoundingClientRect(); (rows[Math.round(r.top)] ||= []).push(r) }
      return Object.values(rows).map(rs => Math.round(gr.right - Math.max(...rs.map(r => r.right)))) }""")
    assert all(g <= 1 for g in gaps), gaps  # every row reaches the grid's right edge

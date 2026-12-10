"""The top of Today lines up (2026-12-10, Harun: "we need our service professional"). Measured on the demo data, at
the widths people use: tile numbers share a line and labels start on the next; the replies list's subjects start at
one x whatever the tag; no doubled rule above the Shortlist; the Shortlist's buttons line up with the role above."""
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
def demo_live(tmp_path_factory):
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
    yield {"url": f"http://127.0.0.1:{port}", "s": s, "db": db}
    server.should_exit = True
    t.join(5)


def _today(demo_live, browser, width):
    ctx = browser.new_context(viewport={"width": width, "height": 1000})
    ctx.add_cookies([{"name": auth.COOKIE, "value": auth.make_cookie(auth.load(demo_live["s"].data_dir)),
                      "url": demo_live["url"]}])
    page = ctx.new_page()
    page.goto(demo_live["url"] + "/")
    page.wait_for_selector(".tiles .tile")
    page.wait_for_timeout(300)
    return page


from contextlib import contextmanager


@contextmanager
def _without_coach(demo_live):
    """The Shortlist as it shows with no coach run that day: when the coach has run, roles it picked leave the
    Shortlist for Today's three, and in the demo that can be all of them."""
    from autoapply import coachday
    coachday.ensure(demo_live["db"])
    db = demo_live["db"].conn
    rows = db.execute("select * from coach_day").fetchall()
    db.execute("delete from coach_day")
    db.commit()
    try:
        yield
    finally:
        db.executemany("insert into coach_day values (" + ",".join("?" * len(rows[0])) + ")", rows) if rows else None
        db.commit()


def _spread(xs):
    return max(xs) - min(xs)


@pytest.mark.parametrize("width", [1440, 1280, 1024, 390])
def test_tile_numbers_and_labels_share_their_lines(demo_live, browser, width):
    page = _today(demo_live, browser, width)
    rows = page.evaluate("""() => [...document.querySelectorAll('.tiles .tile')].map(t => {
      const r = t.getBoundingClientRect();
      return {row: Math.round(r.top), dd: t.querySelector('dd').getBoundingClientRect().top - r.top,
              dt: t.querySelector('dt').getBoundingClientRect().top - r.top} })""")
    for row in {r["row"] for r in rows}:
        same = [r for r in rows if r["row"] == row]
        assert _spread([r["dd"] for r in same]) <= 1 and _spread([r["dt"] for r in same]) <= 1, same


def test_short_tile_labels_stay_on_one_line(demo_live, browser):
    page = _today(demo_live, browser, 1440)
    lines = page.evaluate("""() => [...document.querySelectorAll('.tiles .tile dt')].map(d =>
      [d.textContent.trim(), Math.round(d.getBoundingClientRect().height / parseFloat(getComputedStyle(d).lineHeight))])""")
    for text, n in lines:
        if len(text) <= 17:  # "applications sent", "replies this week"-length labels
            assert n == 1, (text, n)


@pytest.mark.parametrize("width", [1440, 390])
def test_reply_subjects_start_at_one_x(demo_live, browser, width):
    page = _today(demo_live, browser, width)
    xs = page.evaluate("() => [...document.querySelectorAll('.feed li:not(.empty) > span:nth-child(2)')].map(s => s.getBoundingClientRect().left)")
    assert len(xs) >= 3 and _spread(xs) <= 1, xs


def test_no_doubled_rule_above_the_shortlist(demo_live, browser):
    with _without_coach(demo_live):
        page = _today(demo_live, browser, 1440)
    gap = page.evaluate("""() => { const g = [...document.querySelectorAll('.group-h')].find(x => x.textContent.includes('Shortlist'));
      const r = g.previousElementSibling.getBoundingClientRect(), b = getComputedStyle(g.previousElementSibling).borderBottomWidth;
      return [b, getComputedStyle(g).borderTopWidth] }""")
    assert "0px" in gap, gap  # one rule between the last ready role and the Shortlist, not two


@pytest.mark.parametrize("width", [1440, 390])
def test_shortlist_buttons_line_up_with_the_role(demo_live, browser, width):
    with _without_coach(demo_live):
        page = _today(demo_live, browser, width)
    d = page.evaluate("""() => { const row = document.querySelector('.ready.short');
      const t = row.querySelector('.t').getBoundingClientRect().left;
      const b = [...row.querySelectorAll('.acts button, .acts a, .acts summary')].find(x => x.checkVisibility({visibilityProperty: true}) && x.getBoundingClientRect().width);
      const r = document.createRange(); r.selectNodeContents(b);
      return [t, r.getBoundingClientRect().left] }""")
    assert abs(d[0] - d[1]) <= 2, d


@pytest.mark.parametrize("width", [1440, 390])
def test_todo_titles_start_at_one_x(demo_live, browser, width):
    page = _today(demo_live, browser, width)
    xs = page.evaluate("""() => [...document.querySelectorAll('.todo .t > span:not(.pill)')].map(s => {
      const r = document.createRange(); r.selectNodeContents(s); return r.getBoundingClientRect().left })""")
    assert len(xs) >= 3 and _spread(xs) <= 1, xs


def test_a_tile_label_never_starts_a_line_with_a_dot(demo_live, browser):
    page = _today(demo_live, browser, 1440)
    bad = page.evaluate("""() => [...document.querySelectorAll('.tiles .tile dt')].flatMap(d => {
      const out = [], w = document.createTreeWalker(d, NodeFilter.SHOW_TEXT); let n;
      while ((n = w.nextNode())) for (let i = 0; i < n.textContent.length; i++) if (n.textContent[i] === '\\u00b7') {
        const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1);
        if (r.getBoundingClientRect().left - d.getBoundingClientRect().left < 2) out.push(d.textContent) }
      return out })""")
    assert not bad, bad

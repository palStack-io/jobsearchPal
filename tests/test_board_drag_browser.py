"""Board cards drag between columns (Harun, 2026-12-10): mouse drags at once, touch after a short press so the
columns still scroll; a plain click only picks the card. A drop posts the same /board/move form as the Move button."""
from datetime import datetime

import pytest

pytest.importorskip("playwright.sync_api")
from test_guide_browser import _page, browser, live  # noqa: E402,F401  (shared live server and browser fixtures)

from autoapply import board, leads  # noqa: E402
from test_leads import LINKEDIN  # noqa: E402

KEY = leads.key("Initech", "Staff Data Engineer, Platform")


def _board(live, browser, **kw):
    db = live["db"]
    leads.save(db, leads.parse(LINKEDIN), "Linkedin", datetime(2026, 11, 3, 9), {}, set())
    board.add(db, KEY)
    page = _page(live, browser, **kw)
    page.goto(live["url"] + "/leads?view=board")
    page.evaluate("document.querySelectorAll('.pg-layer,.pg-card').forEach(e=>e.remove())")  # first-run tour
    return page


def _col(live):
    return next(c["col"] for c in board.cards(live["db"]) if c["key"] == KEY)


def _centre(page, sel):
    b = page.locator(sel).first.bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + min(b["height"] / 2, 60)


def test_mouse_drag_moves_a_card(live, browser):
    page = _board(live, browser)
    x, y = _centre(page, f'.bd-card[data-card="{KEY}"]')
    tx, ty = _centre(page, '.bd-col[data-col="2"]')
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 20, y + 5, steps=4)
    assert page.locator(".bd-card.dragging").count() == 1
    page.mouse.move(tx, ty, steps=12)
    assert page.locator('.bd-col[data-col="2"].drop').count() == 1
    with page.expect_navigation():
        page.mouse.up()
    assert _col(live) == 2
    assert page.locator(f'.bd-col[data-col="2"] .bd-card[data-card="{KEY}"].landed').count() == 1
    assert page.errors == []


def test_click_still_only_picks_the_card(live, browser):
    page = _board(live, browser)
    page.locator(f'.bd-card[data-card="{KEY}"]').click()
    assert page.locator(f'.bd-panel[data-panel="{KEY}"]').is_visible()
    assert _col(live) == 0 and page.errors == []


def test_escape_cancels_a_drag(live, browser):
    page = _board(live, browser)
    x, y = _centre(page, f'.bd-card[data-card="{KEY}"]')
    tx, ty = _centre(page, '.bd-col[data-col="3"]')
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(tx, ty, steps=12)
    page.keyboard.press("Escape")
    page.mouse.up()
    page.wait_for_timeout(300)
    assert _col(live) == 0 and page.locator(".bd-card.dragging, .bd-drag-ghost").count() == 0


def test_touch_press_then_drag_moves_a_card(live, browser):
    page = _board(live, browser)
    cdp = page.context.new_cdp_session(page)
    x, y = _centre(page, f'.bd-card[data-card="{KEY}"]')
    tx, ty = _centre(page, '.bd-col[data-col="1"]')

    def touch(kind, px, py):
        pts = [] if kind == "touchEnd" else [{"x": px, "y": py}]
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": pts})

    touch("touchStart", x, y)
    page.wait_for_timeout(450)  # the press that starts a touch drag
    for i in range(1, 11):
        touch("touchMove", x + (tx - x) * i / 10, y + (ty - y) * i / 10)
        page.wait_for_timeout(16)
    with page.expect_navigation():
        touch("touchEnd", tx, ty)
    assert _col(live) == 1


def test_phone_drag_scrolls_the_columns_and_drops_where_the_finger_is(live, browser):
    """At 390px the columns scroll sideways; holding a card at the edge scrolls them, and the drop goes to the column
    under the finger after that scroll, not the one it was over before."""
    page = _board(live, browser, width=390, height=844)
    cdp = page.context.new_cdp_session(page)
    x, y = _centre(page, f'.bd-card[data-card="{KEY}"]')

    def touch(kind, px, py):
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if kind == "touchEnd" else [{"x": px, "y": py}]})

    touch("touchStart", x, y)
    page.wait_for_timeout(450)
    for i in range(1, 16):
        touch("touchMove", x + (350 - x) * i / 15, y)
        page.wait_for_timeout(16)
    page.wait_for_function("document.querySelector('.bd-cols').scrollLeft > 300")
    page.wait_for_timeout(100)
    page.wait_for_timeout(400)  # still finger at the edge until the columns stop: the target followed the scroll
    near = page.evaluate("""[...document.querySelectorAll('.bd-col')].map(c=>{const r=c.getBoundingClientRect();
        return [Math.abs(350-(r.left+r.right)/2), c.dataset.col]}).sort((a,b)=>a[0]-b[0])[0][1]""")
    assert page.locator(".bd-col.drop").get_attribute("data-col") == near
    for i in range(1, 6):  # back to the middle of the screen, over whichever column has scrolled there
        touch("touchMove", 350 - 120 * i / 5, y)
        page.wait_for_timeout(16)
    page.wait_for_timeout(100)
    over = page.evaluate(f"document.elementFromPoint(230,{y}).closest('.bd-col').dataset.col")
    assert page.locator(".bd-col.drop").get_attribute("data-col") == over
    with page.expect_navigation():
        touch("touchEnd", 230, y)
    assert _col(live) == int(over) and int(over) > 0

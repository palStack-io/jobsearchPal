"""The rail, the phone tab bar and the account menu (redesign, 2026-12-09)."""
import re
from datetime import date, timedelta

import pytest

LABELS = ["Today", "Roles", "Applied", "Progress", "Inbox"]


def _make(tmp_path, claiming=False, demo=False, monkeypatch=None):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir(exist_ok=True)
    raw = {"data_dir": str(tmp_path / "data")}
    if claiming:
        raw["work_search"] = {"label": "DUA", "weekly_minimum": 3, "claiming": True, "certify_day": "Sunday",
                              "claim_start": (date.today() - timedelta(weeks=2)).isoformat(), "weeks_allowed": 26}
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw=raw)
    return make(s, DB(tmp_path / "data" / "autoapply.db"))


@pytest.fixture
def client(tmp_path):
    return _make(tmp_path)


def _block(html: str, cls: str) -> str:
    m = re.search(rf'<nav class="{cls}"[^>]*>(.*?)</nav>', html, re.S)
    assert m, f"no nav.{cls}"
    return m.group(1)


def _labels(block: str) -> list[str]:
    return re.findall(r'<span class="lbl">([^<]+)</span>', block)


def test_rail_and_tabbar_list_the_five_places(client):
    html = client.get("/").text
    assert _labels(_block(html, "nav")) == LABELS
    assert _labels(_block(html, "tabbar")) == LABELS


@pytest.mark.parametrize("path,label", [("/", "Today"), ("/roles", "Roles"), ("/roles?view=board", "Roles"),
                                        ("/applied", "Applied"), ("/progress", "Progress"),
                                        ("/progress/skills", "Progress"), ("/inbox", "Inbox")])
def test_current_place_is_marked(client, path, label):
    html = client.get(path).text
    for cls in ("nav", "tabbar"):
        cur = re.findall(r'<a [^>]*aria-current="page"[^>]*>.*?<span class="lbl">([^<]+)</span>', _block(html, cls), re.S)
        assert cur == [label], (cls, cur)


def test_work_search_log_counts_as_progress(tmp_path):
    html = _make(tmp_path, claiming=True).get("/dua").text
    cur = re.findall(r'<a [^>]*aria-current="page"[^>]*>.*?<span class="lbl">([^<]+)</span>', _block(html, "nav"), re.S)
    assert cur == ["Progress"]
    assert 'data-guide="worksearch"' in _block(html, "nav")


def test_account_menu_holds_the_rest(client):
    html = client.get("/").text
    m = re.search(r'<details class="acct"[^>]*>(.*?)</details>', html, re.S)
    assert m, "no account menu"
    menu = m.group(1)
    for href in ('href="/setup"', 'href="/resume/check"', 'href="/letters"', 'action="/sync"', 'action="/logout"'):
        assert href in menu, href
    assert 'class="applied-open' in menu and 'aria-label="Theme"' in menu


def test_rail_has_no_filled_button(client):
    html = client.get("/").text
    side = re.search(r'<aside class="side"[^>]*>(.*?)</aside>', html, re.S).group(1)
    assert "btn primary" not in side and "btn sm primary" not in side


def test_more_is_the_phone_account_page(client):
    main = re.search(r'<main class="main"[^>]*>(.*?)</main>', client.get("/more").text, re.S).group(1)
    for href in ('href="/setup"', 'href="/resume/check"', 'href="/letters"'):
        assert href in main
    for gone in ('href="/stats"', 'href="/skills"', 'href="/emails"'):  # those are Progress and Inbox now
        assert gone not in main

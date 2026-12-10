"""Focused screens (redesign, 2026-12-09): welcome and the check-in pages open without the rail or the tab bar, with one
way back to Today, so a person in a hard moment sees one thing."""
import pytest


@pytest.fixture
def client(tmp_path):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir()
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    return make(s, DB(tmp_path / "data" / "autoapply.db"))


@pytest.mark.parametrize("path", ["/welcome?step=0", "/situation", "/think", "/reflect", "/plan/tomorrow"])
def test_focused_screen_has_no_shell(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert 'class="tabbar"' not in r.text and '<aside class="side"' not in r.text
    assert 'href="/">Back to Today</a>' in r.text


@pytest.mark.parametrize("path", ["/", "/roles", "/progress"])
def test_other_pages_keep_the_shell(client, path):
    html = client.get(path).text
    assert 'class="tabbar"' in html and '<aside class="side"' in html
    assert "Back to Today</a>" not in html


def test_reflect_has_one_way_back(client):
    # Polish pass (2026-12-10): the focused layout's Back to Today and the page's own Back sat one above the other.
    html = client.get("/reflect").text
    assert "← Back</a>" not in html
    assert 'href="/plan/tomorrow">← Back</a>' in client.get("/reflect?back=/plan/tomorrow").text

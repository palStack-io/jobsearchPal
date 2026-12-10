"""New addresses for the five places (redesign, 2026-12-09); the old ones keep working through a 303."""
import pytest


@pytest.fixture
def client(tmp_path):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir()
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    return make(s, DB(tmp_path / "data" / "autoapply.db"))


@pytest.mark.parametrize("old,new", [
    ("/leads", "/roles"),
    ("/leads?view=board&card=x", "/roles?view=board&card=x"),
    ("/leads?view=applied&done=Sent", "/applied?done=Sent"),
    ("/stats?tab=sources", "/progress?tab=sources"),
    ("/skills", "/progress/skills"),
    ("/emails?show=all", "/inbox?show=all"),
])
def test_old_address_redirects(client, old, new):
    r = client.get(old, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == new


@pytest.mark.parametrize("path", ["/roles", "/roles?view=board", "/applied", "/progress", "/progress?tab=sources",
                                  "/progress/skills", "/inbox"])
def test_new_address_renders(client, path):
    assert client.get(path).status_code == 200


def test_a_message_survives_the_redirect(client):
    r = client.get("/leads?view=board&done=Moved%20to%20Research%3A%20Brightwater.")
    assert r.url.path == "/roles"
    assert "Moved to Research: Brightwater." in r.text


def test_applied_shows_the_applied_view(client):
    assert 'id="applications"' in client.get("/applied").text
    assert 'id="applications"' not in client.get("/roles").text

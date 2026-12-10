"""Localhost only (desktop app): the dashboard answers only to this computer, so a web page elsewhere can't reach it
through DNS rebinding or post a form to it."""
import pytest
from fastapi.testclient import TestClient

from autoapply import auth, localguard
from autoapply.config import Settings
from autoapply.db import DB
from autoapply.web import make_app
from web_client import EMAIL, PASSWORD


@pytest.mark.parametrize("host", ["127.0.0.1:8787", "localhost:8787", "[::1]:8787", "LOCALHOST", "127.0.0.1"])
def test_this_computer_is_let_in(host):
    assert localguard.refuse("GET", host, None) is None
    assert localguard.refuse("POST", host, "http://127.0.0.1:8787") is None
    assert localguard.refuse("POST", host, None) is None  # no Origin: not a browser page on another site


@pytest.mark.parametrize("host", ["evil.example:8787", "127.0.0.1.evil.example", "", None, "[::1", "localhost.evil:80"])
def test_any_other_host_is_refused(host):
    assert localguard.refuse("GET", host, None)


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://127.0.0.1.evil.example", "garbage"])
def test_a_change_from_another_site_is_refused(origin):
    assert localguard.refuse("POST", "127.0.0.1:8787", origin)
    assert localguard.refuse("GET", "127.0.0.1:8787", origin) is None  # reading a page is the Host check's job


def test_off_unless_asked(monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_LOCAL_ONLY", raising=False)
    assert localguard.on({}) is False and localguard.on({"review": {"local_only": True}}) is True
    monkeypatch.setenv("AUTOAPPLY_LOCAL_ONLY", "1")
    assert localguard.on({}) is True
    monkeypatch.setenv("AUTOAPPLY_LOCAL_ONLY", "0")
    assert localguard.on({"review": {"local_only": True}}) is False


def _app(tmp_path, local_only):
    s = Settings(root=tmp_path, raw={"data_dir": str(tmp_path / "data"), "review": {"local_only": local_only}}, profile={})
    db = DB(s.data_dir / "autoapply.db")
    auth.save(s.data_dir, EMAIL, PASSWORD)
    return make_app(s, db)


def test_dashboard_refuses_a_rebound_name(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_LOCAL_ONLY", raising=False)
    app = _app(tmp_path, True)
    here = TestClient(app, base_url="http://127.0.0.1:8787")
    assert here.get("/login").status_code == 200
    r = here.post("/login", data={"email": EMAIL, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code == 303
    assert here.get("/", follow_redirects=False).status_code == 200
    rebound = TestClient(app, base_url="http://evil.example:8787")
    rebound.cookies = here.cookies  # even holding the cookie, a rebound name gets nothing
    r = rebound.get("/", follow_redirects=False)
    assert r.status_code == 403 and "only answers to this computer" in r.text
    r = here.post("/login", data={"email": EMAIL, "password": PASSWORD}, headers={"origin": "https://evil.example"},
                  follow_redirects=False)
    assert r.status_code == 403


def test_server_installs_are_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_LOCAL_ONLY", raising=False)
    c = TestClient(_app(tmp_path, False), base_url="http://my-server.tailnet.ts.net:8787")
    assert c.get("/login").status_code == 200


def test_send_to_pal_works_on_the_desktop_app(tmp_path, monkeypatch):
    """The desktop app refuses posts from other sites, which once refused the extension too: its requests come from
    chrome-extension://. Extensions (Chrome, Firefox, Safari) get in with the code; a rebound name still doesn't."""
    from autoapply import sendtopal
    from autoapply.prefs import Prefs
    monkeypatch.delenv("AUTOAPPLY_LOCAL_ONLY", raising=False)
    monkeypatch.setenv(sendtopal.KEY, "")
    app = _app(tmp_path, True)
    k = sendtopal.new_key(Prefs(tmp_path / "data", {"data_dir": str(tmp_path / "data")}))
    here = TestClient(app, base_url="http://127.0.0.1:8787")
    job = {"jobs": [{"company": "Hooli", "title": "Data Engineer"}]}
    for origin in ("chrome-extension://abcdefghijklmnop", "moz-extension://1234-5678", "safari-web-extension://AB12"):
        r = here.post("/api/send", json=job, headers={"x-pal-key": k, "origin": origin})
        assert r.status_code == 200, (origin, r.text)
    rebound = TestClient(app, base_url="http://evil.example:8787")
    assert rebound.post("/api/send", json=job, headers={"x-pal-key": k, "origin": "chrome-extension://abc"}).status_code == 403


def test_web_pages_cant_use_send_to_pal_or_burn_its_tries(tmp_path, monkeypatch):
    """A web page the person visits could post to 127.0.0.1 from their browser: refused before the code is checked,
    so it can't count as a wrong try and pause the real extension."""
    from autoapply import sendtopal
    from autoapply.prefs import Prefs
    monkeypatch.delenv("AUTOAPPLY_LOCAL_ONLY", raising=False)
    monkeypatch.setenv(sendtopal.KEY, "")
    app = _app(tmp_path, False)
    k = sendtopal.new_key(Prefs(tmp_path / "data", {"data_dir": str(tmp_path / "data")}))
    c = TestClient(app, base_url="http://127.0.0.1:8787")
    job = {"jobs": [{"company": "Hooli", "title": "Data Engineer"}]}
    for _ in range(8):
        r = c.post("/api/send", json=job, headers={"x-pal-key": "wrong", "origin": "https://evil.example"})
        assert r.status_code == 403
    r = c.post("/api/send", json=job, headers={"x-pal-key": k, "origin": "chrome-extension://abc"})
    assert r.status_code == 200, r.text

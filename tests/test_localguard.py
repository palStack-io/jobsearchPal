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

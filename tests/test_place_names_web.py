"""The five places use their names everywhere a person reads them (polish pass, 2026-12-10): page headings and back
links said Leads, Emails and Dashboard after the nav moved to Roles, Inbox and Today."""
import re
from datetime import datetime

import pytest


@pytest.fixture
def app(tmp_path):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir()
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    db = DB(tmp_path / "data" / "autoapply.db")
    return make(s, db), db


def _h1(html):
    return re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1).strip()


@pytest.mark.parametrize("path,name", [("/roles", "Roles"), ("/applied", "Applied"), ("/inbox", "Inbox")])
def test_place_heading_matches_its_name(app, path, name):
    client, _ = app
    assert _h1(client.get(path).text) == name


def test_back_links_name_the_places(app):
    client, db = app
    from autoapply import leads
    db.upsert_job({"id": "greenhouse:x:1", "ats": "greenhouse", "company": "Acme", "title": "Analyst", "location": "Remote",
                   "url": "https://example.com", "apply_url": "https://example.com", "description": ""})
    leads.save(db, [{"title": "Analyst", "company": "Acme", "location": "Remote", "salary": "", "url": "https://example.com"}],
               "Linkedin", datetime.now(), {"title_keywords": ["analyst"]}, set())
    job = client.get("/job/greenhouse:x:1").text
    assert '<a class="crumb" href="/">← Today</a>' in job and "Dashboard" not in job
    lead = client.get("/lead/" + leads.key("Acme", "Analyst")).text
    assert '<a class="crumb" href="/roles">← Roles</a>' in lead
    assert '<a class="crumb" href="/roles">← Roles</a>' in client.get("/leads/send").text


def test_settings_points_at_the_inbox(app):
    client, _ = app
    html = client.get("/settings").text
    assert 'waits in your <a href="/inbox">Inbox</a>' in html and ">Emails</a> page" not in html

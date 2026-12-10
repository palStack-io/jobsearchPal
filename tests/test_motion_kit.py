"""palstack-motion-kit in jobsearchPal (redesign, 2026-12-09): the kit's motion.css is vendored unchanged and its --mk-*
variables are rendered from the kit's own motion-tokens.json, so no value is copied by hand."""
import hashlib
import re
from pathlib import Path

import pytest

from autoapply import motion

KIT = Path(motion.__file__).parent / "static" / "vendor" / "palstack-motion-kit" / motion.KIT_VERSION


def test_vendored_kit_is_unchanged():
    sums = (KIT / "SHA256SUMS").read_text().split("\n")
    lines = [ln.split() for ln in sums if ln.strip()]
    assert {name.lstrip("./") for _, name in lines} >= {"motion.css", "motion-tokens.json", "VERSION"}
    for digest, name in lines:
        assert hashlib.sha256((KIT / name).read_bytes()).hexdigest() == digest, f"{name} was edited by hand: re-vendor it"


def test_css_vars_follow_the_kit_tokens():
    v = motion.css_vars()
    assert "--mk-ease-enter:cubic-bezier(0.16,1,0.3,1);" in v
    assert "--mk-slow:400ms;" in v and "--mk-fast:150ms;" in v
    assert "--mk-shadow-rest:0 1px 2px 0px rgba(var(--mk-shadow-rgb), 0.08);" in v
    assert "--mk-depth-pop-scale:1.04;" in v


def test_every_variable_motion_css_uses_is_defined():
    used = set(re.findall(r"--mk-[a-z0-9-]+", (KIT / "motion.css").read_text()))
    app_set = {"--mk-accent", "--mk-track", "--mk-shadow-rgb", "--mk-"}  # colours the app sets; "--mk-" is the prose mention
    defined = set(re.findall(r"(--mk-[a-z0-9-]+):", motion.css_vars()))
    assert used - app_set - defined == set()


@pytest.fixture
def client(tmp_path):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir()
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    return make(s, DB(tmp_path / "data" / "autoapply.db"))


def test_pages_link_the_kit(client):
    html = client.get("/").text
    assert f"/static/vendor/palstack-motion-kit/{motion.KIT_VERSION}/motion.css" in html
    assert f'href="/static/motion-vars.css?v={motion.KIT_VERSION}"' in html
    assert "--mk-slow:400ms;" not in html  # the same on every page: served once, cached, not inline
    assert "--mk-shadow-rgb:60, 45, 20;" in html
    assert "--t-12:12px;" in html and "--t-34:34px;" in html


def test_kit_variables_are_a_cached_stylesheet(client):
    r = client.get(f"/static/motion-vars.css?v={motion.KIT_VERSION}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")
    assert r.text == ":root{" + motion.css_vars() + "}"
    assert "immutable" in r.headers["cache-control"]

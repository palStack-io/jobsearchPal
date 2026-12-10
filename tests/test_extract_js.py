"""Send to Pal's page reader (extension/extract.js) in a real browser: a posting's HTML becomes text without anything
in it loading or running."""
import json
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parent.parent

POSTING = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Data Engineer",
           "hiringOrganization": {"@type": "Organization", "name": "Brightwater"},
           "description": "<p>Build <b>pipelines</b>.</p><img src='http://127.0.0.1:9/x.png' onerror='window.__ran=1'>",
           "datePosted": "2026-12-09"}
ESCAPED = dict(POSTING, title="Analytics Engineer", description="&lt;p&gt;Own the &lt;b&gt;models&lt;/b&gt;.&lt;/p&gt;")


def read(posting):
    html = ("<html><head><script type='application/ld+json'>" + json.dumps(posting).replace("</", "<\\/")
            + "</script></head><body><h1>job</h1></body></html>")
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # no browser installed here
            pytest.skip(f"no chromium: {e}")
        pg = b.new_page()
        pg.route("https://careers.brightwater.example/job", lambda r: r.fulfill(body=html, content_type="text/html"))
        pg.goto("https://careers.brightwater.example/job")
        pg.add_script_tag(path=str(ROOT / "extension" / "extract.js"))
        out = pg.evaluate("palExtract()")
        pg.wait_for_timeout(300)
        ran = pg.evaluate("window.__ran || 0")
        b.close()
    return out, ran


def test_a_postings_html_becomes_text_and_nothing_in_it_runs():
    out, ran = read(POSTING)
    assert out["one"]["title"] == "Data Engineer" and out["one"]["company"] == "Brightwater"
    assert out["one"]["description"] == "Build pipelines."
    assert ran == 0


def test_twice_escaped_html_is_read_as_text():
    out, _ = read(ESCAPED)
    assert out["one"]["description"] == "Own the models."


def test_style_and_script_text_stay_out_of_the_description():
    out, _ = read(dict(POSTING, description="<style>.x{color:red}</style><p>Ship <b>reports</b>.</p><script>var a=1</script>"))
    assert out["one"]["description"] == "Ship reports."

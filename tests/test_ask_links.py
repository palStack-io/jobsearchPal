"""Ask reads a pasted job link or posting (2026-12-10): no AI, and nothing fetched in the demo."""
from datetime import datetime

from autoapply import demo, leads, people
from autoapply.ask import links
from test_daily import make
from test_paste import FIX

NOW = datetime(2026, 12, 10, 10, 0)
GH = "https://boards.greenhouse.io/hooli/jobs/4242?gh_src=x"
GH_JOBS = [{"id": "greenhouse:hooli:4242", "title": "Data Lead", "location": "Remote",
            "url": "https://boards.greenhouse.io/hooli/jobs/4242", "description": "<p>Own dbt.</p><p>Pay: $150,000 - $180,000</p>"}]
WD = "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Boston-MA/Data-Engineer_R-2291"
FETCH = {"greenhouse": lambda slug: GH_JOBS}


def test_looks_like_posting():
    assert links.looks_like_posting(GH) and links.looks_like_posting(FIX("paste_linkedin.txt"))
    assert not links.looks_like_posting("who should I follow up with")


def test_a_greenhouse_link_is_read_with_a_plan_of_five(tmp_path):
    s, db, _ = make(tmp_path)
    r = links.read(db, s, GH, fetchers=FETCH, now=NOW)
    assert r["mode"] == "read" and r["fields"]["company"] == "Hooli" and r["fields"]["title"] == "Data Lead"
    assert r["site"] == "Greenhouse" and not r["by_hand"] and r["applied"] == ""
    assert len(r["plan"]) == 5 and r["plan"][3]["t"] == "Fill the Greenhouse form" and r["plan"][3]["cost"] == "AI"
    assert r["plan"][0]["cost"] == "free" and r["key"] == leads.key("Hooli", "Data Lead")


def test_a_workday_link_is_read_from_its_own_words(tmp_path):
    s, db, _ = make(tmp_path)
    r = links.read(db, s, WD, now=NOW)
    f = r["fields"]
    assert r["mode"] == "check" and r["by_hand"] and r["site"] == "Workday"
    assert (f["company"], f["title"]) == ("Acme", "Data Engineer") and f["location"].startswith("Boston")
    assert r["plan"][-1]["t"] == "Put your kit together" and "by hand" in r["plan"][3]["note"]


def test_a_site_it_cannot_read_asks_for_the_text(tmp_path):  # RF1
    s, db, _ = make(tmp_path)
    r = links.read(db, s, "https://www.linkedin.com/jobs/view/123", now=NOW)
    assert r["mode"] == "need_text" and r["fields"]["title"] == "" and r["plan"] == []
    assert "Paste the posting" in r["note"]


def test_a_role_already_applied_to_says_so(tmp_path):  # RF2
    s, db, _ = make(tmp_path)
    db.update("gh:a:1", status="submitted", submitted_at="2026-11-30 10:00")
    jobs = [{**GH_JOBS[0], "title": "Senior Analytics Engineer"}]
    r = links.read(db, s, "https://boards.greenhouse.io/acme/jobs/4242", fetchers={"greenhouse": lambda slug: jobs}, now=NOW)
    assert r["applied"] and "2026-11-30" in r["applied"]


def test_people_you_know_there(tmp_path):
    s, db, _ = make(tmp_path)
    people.replace_connections(db, [{"first": "Ana", "last": "Ruiz", "name": "Ana Ruiz", "url": "", "email": "",
                                     "company": "Hooli Inc", "position": "Analyst", "connected_on": ""}])
    assert links.read(db, s, GH, fetchers=FETCH, now=NOW)["know"] == ["Ana Ruiz"]


def test_pasted_text_is_read(tmp_path):
    s, db, _ = make(tmp_path)
    r = links.read(db, s, FIX("paste_linkedin.txt"), now=NOW)
    assert r["mode"] in ("read", "check") and r["fields"]["title"]


def test_the_demo_answers_its_samples_and_fetches_nothing(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    monkeypatch.setattr(demo, "ON", True)

    def boom(slug):
        raise AssertionError("fetched in the demo")
    url = next(u for u in demo.SAMPLE_LINKS if "greenhouse" in u)
    r = links.read(db, s, url, fetchers={"greenhouse": boom}, now=NOW)
    assert r["mode"] == "read" and r["fields"]["title"] == demo.SAMPLE_LINKS[url]["title"]
    r = links.read(db, s, GH, fetchers={"greenhouse": boom}, now=NOW)
    assert r["mode"] == "need_text"


def test_pasted_text_from_an_unknown_site_says_the_application_form(tmp_path):
    s, db, _ = make(tmp_path)
    r = links.read(db, s, FIX("paste_linkedin.txt"), now=NOW)
    assert all("the  " not in p["t"] and "the the" not in p["t"] for p in r["plan"])


def test_an_account_site_word_in_the_path_is_not_an_account_site(tmp_path):  # review: ACCOUNT_HOSTS on the host only
    s, db, _ = make(tmp_path)
    r = links.read(db, s, "https://www.linkedin.com/jobs/view/ukg-payroll-specialist-123", now=NOW)
    assert r["mode"] == "need_text" and r["fields"]["title"] == ""


def test_a_broken_link_never_crashes(tmp_path):  # review: urlparse ValueError
    s, db, _ = make(tmp_path)
    for bad in ("https://[bad", "https://acme[1]"):
        assert links.looks_like_posting(bad) in (True, False)
        assert links.read(db, s, bad, now=NOW)["mode"] == "need_text"


def test_a_lead_you_already_applied_to_says_so(tmp_path):  # review: existing lead skips same_role
    s, db, _ = make(tmp_path)
    k = leads.add_pasted(db, s, {"company": "Hooli", "title": "Data Lead", "description": "x"})["key"]
    db.conn.execute("update leads set status = 'applied' where key = ?", (k,))
    db.conn.commit()
    r = links.read(db, s, GH, fetchers=FETCH, now=NOW)
    assert r["applied"] and r["plan"] == []


def test_pasted_text_keeps_the_link_it_came_from(tmp_path):  # review: need_text resend drops the URL
    s, db, _ = make(tmp_path)
    r = links.read(db, s, FIX("paste_linkedin.txt"), now=NOW, url="https://www.linkedin.com/jobs/view/123")
    assert r["fields"]["url"] == "https://www.linkedin.com/jobs/view/123"


def test_a_run_that_ends_prepped_counts_as_ready(tmp_path):  # review: apply mode ending prepped
    s, db, _ = make(tmp_path)
    k = leads.add_pasted(db, s, {"company": "Acme", "title": "Analytics Lead", "description": "x"})["key"]
    db.conn.execute("update leads set job_id = 'wd:c:3' where key = ?", (k,))
    db.conn.commit()
    db.update("wd:c:3", status="prepped")
    st = links.progress(db, s, k, running=False, by_hand=False)
    assert st["done"] and st["cta"] == "Open your kit"


def test_only_jobvite_itself_counts_as_its_account_site():
    from autoapply.ask.links import _site
    assert _site("https://jobs.jobvite.com/acme/job/oX1/apply")[1] is True
    assert _site("https://notjobvite.com/acme/apply")[1] is False


def test_a_long_run_of_links_is_answered_quickly():
    import time
    from autoapply.ask import links
    t = "http://" * 20000 + " x"
    start = time.monotonic()
    links._looks_like_broken_link(t)
    assert time.monotonic() - start < 0.5
    assert links._looks_like_broken_link("https://example") is True
    assert links._looks_like_broken_link("https://example.com/jobs and more") is False

"""Ask's answers (2026-12-10): read from the person's own record, no AI, misses kept on this computer."""
import json
from datetime import datetime

from autoapply import dayplan, leads, people
from autoapply.ask import engine, misses
from test_daily import make

NOW = datetime(2026, 12, 10, 10, 0)


def _last_is_source(a):
    assert a["blocks"][-1]["t"] == "source" and a["blocks"][-1]["text"].endswith("no AI used"), a


def test_followups_list_quiet_applications(tmp_path):
    s, db, _ = make(tmp_path)
    db.update("gh:a:1", status="submitted", submitted_at="2026-11-26 09:00")
    a = engine.answer(db, s, "who should I follow up with", NOW)
    assert a["kind"] == "followups.due"
    rows = next(b for b in a["blocks"] if b["t"] == "rows")["rows"]
    assert rows[0]["a"] == "Acme" and rows[0]["href"] == "/job/gh%3Aa%3A1" and rows[0]["go"] == "Draft a note"
    _last_is_source(a)


def test_followups_none_says_so(tmp_path):
    s, db, _ = make(tmp_path)
    a = engine.answer(db, s, "who should I follow up with", NOW)
    assert a["blocks"][0]["t"] == "verdict" and "Nobody" in a["blocks"][0]["text"]


def test_week_claim_ring(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    monkeypatch.setattr(dayplan, "dua_strip", lambda db, s, today: {
        "label": "Dec 7 to 13", "done": 2, "floor": 3, "left_line": "1 more by Saturday covers this week",
        "claim_day": "Sunday", "next_step": None, "weeks_left": 20, "weeks_allowed": 26})
    a = engine.answer(db, s, "how is my claim week", NOW)
    ring = next(b for b in a["blocks"] if b["t"] == "ring")
    assert (ring["done"], ring["floor"]) == (2, 3) and "1 more" in ring["line"]
    _last_is_source(a)


def test_week_claim_when_not_claiming(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    monkeypatch.setattr(dayplan, "dua_strip", lambda db, s, today: None)
    a = engine.answer(db, s, "how is my claim week", NOW)
    assert "not claiming" in a["blocks"][0]["text"].lower()


def test_people_at_company_matches_loose_names(tmp_path):  # RF3
    s, db, _ = make(tmp_path)
    leads.add_pasted(db, s, {"company": "Harbor AI", "title": "Data Lead", "description": "x"})
    people.replace_connections(db, [{"first": "Riley", "last": "Chen", "name": "Riley Chen", "url": "", "email": "",
                                     "company": "Harbor AI", "position": "Staff Engineer", "connected_on": ""}])
    a = engine.answer(db, s, "who do I know at harbor ai, inc", NOW)
    assert a["kind"] == "people.at_company"
    rows = next(b for b in a["blocks"] if b["t"] == "rows")["rows"]
    assert rows[0]["a"] == "Riley Chen" and "Staff Engineer" in rows[0]["b"]
    _last_is_source(a)


def test_people_without_a_company_asks_which(tmp_path):
    s, db, _ = make(tmp_path)
    a = engine.answer(db, s, "who do I know at", NOW)
    assert "Which company" in a["blocks"][0]["text"]


def test_roles_best_lists_ready_then_top_leads(tmp_path):
    s, db, _ = make(tmp_path)
    db.update("gh:a:1", status="filled")
    leads.add_pasted(db, s, {"company": "Hooli", "title": "Analytics Engineer", "description": "dbt " * 40})
    a = engine.answer(db, s, "what should I apply to", NOW)
    rows = next(b for b in a["blocks"] if b["t"] == "rows")["rows"]
    assert rows[0]["a"] == "Acme" and rows[0]["go"] == "Review"
    assert any(r["a"] == "Hooli" for r in rows) and len(rows) <= 4
    _last_is_source(a)


def test_a_miss_offers_chips_and_is_kept_locally(tmp_path):
    s, db, _ = make(tmp_path)
    a = engine.answer(db, s, "what's the weather", NOW)
    assert a["kind"] is None and any(b["t"] == "chips" and b["items"] for b in a["blocks"])
    assert a["blocks"][-1]["text"].startswith("Not matched")
    lines = (s.data_dir / "ask-misses.jsonl").read_text().splitlines()
    assert json.loads(lines[-1])["q"] == "what's the weather"


def test_misses_drop_entries_older_than_90_days(tmp_path):
    (tmp_path / "ask-misses.jsonl").write_text(json.dumps({"at": "2026-08-01T00:00:00", "q": "old"}) + "\n")
    misses.log(tmp_path, "new one", NOW)
    qs = [json.loads(l)["q"] for l in (tmp_path / "ask-misses.jsonl").read_text().splitlines()]
    assert qs == ["new one"]


def test_the_longest_matching_company_wins(tmp_path):  # review: raw-length sort, first "at"
    from autoapply.ask import resolvers
    s, db, _ = make(tmp_path)
    for co in ("Harbor AI, Inc.", "Harbor AI Labs"):
        leads.add_pasted(db, s, {"company": co, "title": "Data Lead", "description": "x"})
    assert resolvers.company_in(db, "who do I know at Harbor AI Labs") == "Harbor AI Labs"
    assert resolvers.company_in(db, "who do I know at Batch at Scale") == "batch at scale"

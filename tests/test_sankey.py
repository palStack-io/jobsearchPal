"""Where your applications went (2026-12-10, Harun picked option A): a Sankey from Sent to replies, interviews and offers."""
from datetime import date, timedelta

from autoapply import sankey, stats


def _job(i, outcome=None, days=10):
    return {"id": f"tracker:{i}", "status": "submitted", "submitted_at": (date(2026, 12, 10) - timedelta(days=days)).isoformat(),
            "outcome": outcome, "outcome_at": None}


def _flow(jobs):
    for j in jobs:
        j["state"] = j["outcome"] or ("no reply" if days_ago(j) > 30 else "waiting")
    return stats.flow(jobs)


def days_ago(j):
    return (date(2026, 12, 10) - date.fromisoformat(j["submitted_at"])).days


def test_flow_follows_sent_to_offer():
    jobs = ([_job(i, "rejected") for i in range(7)] + [_job(10 + i, "interview") for i in range(3)] + [_job(20, "offer")]
            + [_job(30 + i, None, days=40) for i in range(15)] + [_job(50 + i, None) for i in range(4)] + [_job(60 + i, "confirmed") for i in range(2)])
    f = _flow(jobs)
    links = {(a, b): v for a, b, v in f["links"]}
    assert links == {("sent", "heard"): 11, ("sent", "none"): 15, ("sent", "wait"): 6,
                     ("heard", "intv"): 4, ("heard", "closed"): 7, ("intv", "offer"): 1, ("intv", "talk"): 3}
    assert f["names"]["heard"] == "Heard back" and f["names"]["none"] == "No reply yet" and f["names"]["talk"] == "Still talking"


def test_empty_steps_are_left_out():
    f = _flow([_job(i, "rejected") for i in range(2)] + [_job(9, None)])
    assert {(a, b) for a, b, _ in f["links"]} == {("sent", "heard"), ("sent", "wait"), ("heard", "closed")}


def test_nothing_sent_draws_nothing():
    assert stats.flow([])["links"] == []


def test_layout_keeps_every_band_inside_its_nodes():
    f = _flow([_job(i, "rejected") for i in range(7)] + [_job(10 + i, "interview") for i in range(4)] + [_job(30 + i, None) for i in range(5)])
    lay = sankey.layout(f["cols"], f["links"], f["names"], width=960, height=300)
    by = {n["key"]: n for n in lay["nodes"]}
    assert by["sent"]["value"] == 16 and by["sent"]["x"] == 0
    for n in lay["nodes"]:
        assert 0 <= n["y"] and n["y"] + n["h"] <= 300 + 0.5, n
        assert n["x"] + n["w"] <= 960 - sankey.LABEL_W + 0.5
    # the bands leaving a node fill it exactly, top to bottom
    out = [b for b in lay["links"] if b["src"] == "sent"]
    assert abs(sum(b["width"] for b in out) - by["sent"]["h"]) < 0.5
    assert all(b["path"].startswith("M") and b["path"].count("C") == 2 and b["path"].endswith("Z") for b in lay["links"])  # filled shapes


def test_progress_shows_the_flow(tmp_path):
    from web_client import client
    from autoapply.config import Settings
    from autoapply.db import DB
    (tmp_path / "data").mkdir()
    db = DB(tmp_path / "data" / "autoapply.db")
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    today = date.today().isoformat()
    for i, out in enumerate(["rejected", "interview", None]):
        db.upsert_job({"id": f"tracker:{i}", "ats": "", "company": f"Co{i}", "title": "Engineer", "location": "", "url": "", "apply_url": "", "description": ""})
        db.update(f"tracker:{i}", status="submitted", submitted_at=today, outcome=out)
    html = client(s, db).get("/progress").text
    assert 'class="flow"' in html and "Heard back" in html and "Interview" in html
    assert "3 sent: 2 heard back" in html  # the picture's words for a screen reader
    assert "<h2>Funnel</h2>" not in html and "Where applications stand" not in html  # the Sankey shows both


def test_progress_with_nothing_sent_says_so(tmp_path):
    from web_client import client
    from autoapply.config import Settings
    from autoapply.db import DB
    (tmp_path / "data").mkdir()
    db = DB(tmp_path / "data" / "autoapply.db")
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    html = client(s, db).get("/progress").text
    assert 'class="flow"' not in html and "Once you've sent a few applications" in html


def test_labels_in_a_column_never_overlap():
    # an offer of 1 and 3 still talking: two thin nodes a few px apart, whose labels used to sit on each other
    f = _flow([_job(i, "rejected") for i in range(11)] + [_job(10 + i, "interview") for i in range(3)] + [_job(20, "offer")]
              + [_job(30 + i, None, days=40) for i in range(15)] + [_job(50 + i, None) for i in range(2)])
    lay = sankey.layout(f["cols"], f["links"], f["names"], width=960, height=300)
    for col in {n["col"] for n in lay["nodes"]}:
        mids = sorted(n["label_y"] for n in lay["nodes"] if n["col"] == col)
        assert all(b - a >= sankey.LABEL_GAP for a, b in zip(mids, mids[1:])), mids
        assert all(sankey.LABEL_GAP / 2 <= m <= 300 - sankey.LABEL_GAP / 2 for m in mids), mids

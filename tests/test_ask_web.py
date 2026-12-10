"""Ask's routes (2026-12-10): a question, a pasted link, save, get it ready and follow it. JSON in, JSON out."""
from urllib.parse import quote

from autoapply import demo, leads, paste, runlock
from test_ask_links import FETCH, GH
from test_daily import make
from web_client import client

GH_FIELDS = {"company": "Hooli", "title": "Data Lead", "location": "Remote", "work_setting": "remote", "pay": "",
             "url": "https://boards.greenhouse.io/hooli/jobs/4242", "description": "Own dbt."}


def test_ask_a_question(tmp_path):
    s, db, _ = make(tmp_path)
    r = client(s, db).post("/ask", data={"q": "who should I follow up with"})
    assert r.status_code == 200 and r.json()["kind"] == "followups.due" and r.json()["blocks"]


def test_ask_with_a_link_reads_it(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    monkeypatch.setattr(paste, "from_link", lambda url, fetchers=None, _f=paste.from_link: _f(url, FETCH))
    link = client(s, db).post("/ask", data={"q": GH}).json()["link"]
    assert link["mode"] == "read" and link["fields"]["title"] == "Data Lead" and len(link["plan"]) == 5


def test_save_stars_the_role(tmp_path):
    s, db, _ = make(tmp_path)
    r = client(s, db).post("/ask/link/save", data=GH_FIELDS).json()
    assert r["result"] == "added" and r["href"] == "/lead/" + quote(r["key"], safe="")
    assert leads.get(db, r["key"])["status"] == "starred"


def test_save_of_an_applied_role_adds_nothing(tmp_path):  # RF2
    s, db, _ = make(tmp_path)
    db.update("gh:a:1", status="submitted", submitted_at="2026-11-30 10:00")
    r = client(s, db).post("/ask/link/save", data={**GH_FIELDS, "company": "Acme", "title": "Senior Analytics Engineer"}).json()
    assert r["result"] == "applied" and "2026-11-30" in r["why"] and not leads.rows(db)


def test_run_starts_one_role(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    runs = []
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: runs.append(k["env"]))
    c = client(s, db)
    key = c.post("/ask/link/save", data=GH_FIELDS).json()["key"]
    r = c.post("/ask/link/run", data={"key": key, "mode": "prep"}).json()
    assert r == {"started": True, "why": ""}
    assert len(runs) == 1 and runs[0]["AUTOAPPLY_LEAD"] == key and runs[0]["AUTOAPPLY_PREP_ONLY"] == "1"


def test_run_while_a_run_is_going_starts_nothing(tmp_path, monkeypatch):  # RF4
    s, db, _ = make(tmp_path)
    runs = []
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: runs.append(k["env"]))
    c = client(s, db)
    key = c.post("/ask/link/save", data=GH_FIELDS).json()["key"]
    monkeypatch.setattr(runlock, "held", lambda p: True)
    r = c.post("/ask/link/run", data={"key": key, "mode": "apply"}).json()
    assert r["started"] is False and r["why"] == "busy" and not runs


def test_run_of_an_unknown_role_is_404(tmp_path):
    s, db, _ = make(tmp_path)
    assert client(s, db).post("/ask/link/run", data={"key": "nope|x", "mode": "apply"}).status_code == 404


def test_status_follows_the_role(tmp_path):
    s, db, _ = make(tmp_path)
    c = client(s, db)
    key = c.post("/ask/link/save", data=GH_FIELDS).json()["key"]
    st = c.get("/ask/link/status", params={"key": key, "mode": "apply"}).json()
    assert [x["state"] for x in st["steps"]][:2] == ["done", "waiting"] and not st["done"]
    db.upsert_job({"id": "gh:hooli:4242", "ats": "greenhouse", "company": "Hooli", "title": "Data Lead", "location": "",
                   "url": "u", "apply_url": "u", "description": ""})
    db.conn.execute("update leads set job_id = 'gh:hooli:4242' where key = ?", (key,))
    db.conn.commit()
    folder = s.data_dir / "applications" / "hooli"
    folder.mkdir(parents=True)
    (folder / "Doe Resume - Hooli.pdf").write_text("x")
    st = c.get("/ask/link/status", params={"key": key, "mode": "apply"}).json()
    assert [x["state"] for x in st["steps"]] == ["done", "done", "done", "waiting", "waiting"]
    db.update("gh:hooli:4242", status="filled")
    (folder / "Doe Cover Letter - Hooli.pdf").write_text("x")
    st = c.get("/ask/link/status", params={"key": key, "mode": "apply"}).json()
    assert st["done"] and st["href"] == "/job/gh%3Ahooli%3A4242" and st["cta"] == "Review and submit"


def test_demo_allows_asking_and_saving_but_not_running(tmp_path, monkeypatch):
    s, db, _ = make(tmp_path)
    monkeypatch.setattr(demo, "ON", True)
    c = client(s, db)
    assert c.post("/ask", data={"q": "best roles for me"}).status_code == 200
    url = next(iter(demo.SAMPLE_LINKS))
    assert c.post("/ask", data={"q": url}).json()["link"]["mode"] == "read"
    key = c.post("/ask/link/save", data=demo.SAMPLE_LINKS[url]).json()["key"]
    r = c.post("/ask/link/run", data={"key": key, "mode": "apply"}, headers={"x-in-page": "1"})
    assert r.status_code == 403


def test_a_broken_link_is_not_a_server_error(tmp_path):
    s, db, _ = make(tmp_path)
    assert client(s, db).post("/ask", data={"q": "https://[bad"}).status_code == 200


def test_save_and_run_leave_an_applied_lead_alone(tmp_path, monkeypatch):  # review: set_status overwrote applied
    s, db, _ = make(tmp_path)
    runs = []
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: runs.append(k["env"]))
    c = client(s, db)
    key = c.post("/ask/link/save", data=GH_FIELDS).json()["key"]
    db.conn.execute("update leads set status = 'applied' where key = ?", (key,))
    db.conn.commit()
    assert c.post("/ask/link/save", data=GH_FIELDS).json()["result"] == "applied"
    r = c.post("/ask/link/run", data={"key": key, "mode": "apply"}).json()
    assert r == {"started": False, "why": "applied"} and not runs
    assert leads.get(db, key)["status"] == "applied"


def test_posting_text_sent_on_purpose_is_read_whatever_its_length(tmp_path):  # review: short text became a question
    s, db, _ = make(tmp_path)
    text = "Hooli\nData Lead\nRemote\nOwn dbt."
    r = client(s, db).post("/ask", data={"q": text, "posting": "1", "url": "https://www.linkedin.com/jobs/view/9"}).json()
    assert "link" in r and r["link"]["fields"]["url"] == "https://www.linkedin.com/jobs/view/9"


def test_ask_files_are_addressed_by_their_contents(tmp_path):  # a year-long cache must never keep an old Ask
    import hashlib
    from pathlib import Path
    import autoapply
    s, db, _ = make(tmp_path)
    t = client(s, db).get("/").text
    static = Path(autoapply.__file__).parent / "static"
    for name in ("ask.js", "ask.css"):
        h = hashlib.sha256((static / name).read_bytes()).hexdigest()[:10]
        assert f"/static/{name}?v={h}" in t, name

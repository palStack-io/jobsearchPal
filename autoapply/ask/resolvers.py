"""One function per question kind: (db, settings, question, now) -> blocks. Each reads the person's own record and
nothing else; the engine adds the source line."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote

from .. import dayplan, nudges, people
from . import blocks as B
from .router import normalise

ROLES_SHOWN = 4


def _job_href(job_id: str) -> str:
    return "/job/" + quote(str(job_id), safe="")


def followups(db, settings, q: str, now: datetime) -> list[dict]:
    due = [n for n in nudges.compute(db, settings.data_dir, now=now) if n["kind"] in ("application", "chase")]
    if not due:
        return [B.verdict("Nobody to follow up with right now. Applications get a nudge after a quiet week or two.")]
    items = []
    for n in due[:5]:
        job = n.get("job") or {}
        items.append({"a": job.get("company") or n["title"], "b": f"{n['about']} · {n['why']}".strip(" ·"),
                      "href": _job_href(job["id"]) if job.get("id") else "/", "go": "Draft a note"})
    one = len(due) == 1
    return [B.verdict(f"{len(due)} {'follow-up is' if one else 'follow-ups are'} due."), B.rows(items)]


def week_claim(db, settings, q: str, now: datetime) -> list[dict]:
    w = dayplan.dua_strip(db, settings, now.date())
    if not w:
        return [B.verdict("You're not claiming unemployment, so there is no claim week to track. "
                          "Turn it on in Settings if that changes.")]
    covered = w["done"] >= w["floor"]
    out = [B.verdict("This week is covered." if covered else f"{w['done']} of {w['floor']} activities this week."),
           B.ring(w["done"], w["floor"], w["left_line"])]
    extra = []
    if w.get("claim_day"):
        extra.append({"a": "Claim day", "b": w["claim_day"], "href": "/dua#claim", "go": "Open"})
    if w.get("next_step"):
        extra.append({"a": w["next_step"]["title"], "b": w["next_step"]["when"], "href": "/dua#claim", "go": "Open"})
    return out + ([B.rows(extra)] if extra else [])


#: Words that trail a company name in a question ("at brightwater that I know").
TRAIL = re.compile(r"\b(that i know|i know|that|who|for me|please)\b.*$")


def _known_companies(db) -> list[str]:
    names = set()
    for sql in ("select company from leads", "select company from jobs", "select company from connections",
                "select company from found_people"):
        try:
            names |= {r[0] for r in db.conn.execute(sql) if r[0]}
        except Exception:  # a table not made yet on a new install
            continue
    return sorted(names, key=lambda n: len(people.company_key(n)), reverse=True)


def company_in(db, q: str) -> str:
    """The company a question names: one of the person's own companies when it appears in the question, else the
    words after the last "at"."""
    qk = " " + people.company_key(q) + " "
    for name in _known_companies(db):
        k = people.company_key(name)
        if k and f" {k} " in qk:
            return name
    n = normalise(q)
    m = re.search(r"\b(?:know|knows|contacts?|connections?|refer\w*|introduce\w*|anyone|someone)\b.*?\bat\s+(.+)$", n) \
        or re.search(r"\bat\s+(.+)$", n)
    return people.company_key(TRAIL.sub("", m.group(1))) if m else ""


def people_at(db, settings, q: str, now: datetime) -> list[dict]:
    company = company_in(db, q)
    if not company:
        return [B.verdict("Which company? Ask \"who do I know at\" and the name.")]
    found = people.known_at(db, company, limit=6)
    if not found:
        return [B.verdict(f"You don't know anyone at {company} yet."),
                B.rows([{"a": "Find people there", "b": "From your connections and the people you add",
                         "href": "/dua#people", "go": "Open"}])]
    items = [{"a": p["name"], "b": " · ".join(x for x in (p["title"], "connection" if p["kind"] == "connection"
                                                              else "found") if x),
              "href": p["link"] or "/dua#people", "go": "Profile" if p["link"] else "Open"} for p in found]
    n = len(found)
    return [B.verdict(f"You know {n} {'person' if n == 1 else 'people'} at {company}."), B.rows(items)]


def roles_best(db, settings, q: str, now: datetime) -> list[dict]:
    items = [{"a": j["company"], "b": f"{j['title']} · ready to review", "href": _job_href(j["id"]), "go": "Review"}
             for j in db.by_status("filled")][:ROLES_SHOWN]
    try:
        top = db.conn.execute("select key, company, title, score from leads where coalesce(status, 'new') "
                              "not in ('dismissed', 'applied') and job_id is null order by score desc limit ?",
                              (ROLES_SHOWN,)).fetchall()
    except Exception:
        top = []
    for r in top:
        if len(items) >= ROLES_SHOWN:
            break
        items.append({"a": r["company"], "b": f"{r['title']} · fit {r['score'] or 0:.1f}",
                      "href": "/lead/" + quote(r["key"], safe=""), "go": "Open"})
    if not items:
        return [B.verdict("No roles waiting yet. Your next run looks for more.")]
    ready = sum(1 for i in items if i["go"] == "Review")
    head = f"{ready} ready to review, then your best matches." if ready else "Your best matches right now."
    return [B.verdict(head), B.rows(items)]


RESOLVERS = {"followups.due": followups, "week.claim": week_claim, "people.at_company": people_at,
             "roles.best": roles_best}

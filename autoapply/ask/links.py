"""A job link or posting pasted into Ask (2026-12-10): read it with no AI, then show the role, the plan and one
button. Greenhouse, Lever and Ashby links are read through the board's own API (paste.from_link). Workday and the other
account sites are read from the link's own words and shown for checking. Any other site asks for the posting's
text. The demo fetches nothing: its sample links answer from demo.SAMPLE_LINKS."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote, unquote, urlparse

from .. import demo, leads, paste, people
from ..oneshot import ACCOUNT_HOSTS, FORM_ATS

FIELDS = ("company", "title", "location", "work_setting", "pay", "url", "description")
SITES = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby"}
#: Host labels that say nothing about the company ("careers.acme.com" is Acme).
GENERIC_LABELS = {"www", "careers", "jobs", "apply", "boards", "job-boards", "recruiting", "career"}
#: Workday requisition ids at the end of a job slug ("Data-Engineer_R-2291", "_JR12345").
REQ_ID = re.compile(r"[_-](?:[A-Z]{1,4}-?)?\d{3,}(?:-\d+)?$")
NEED_TEXT = "jobsearchPal can't read this site from a link. Paste the posting's text instead."
CHECK_NOTE = "Read from the link's own words: check these before you save."
POSTING_CHARS, POSTING_LINES = 300, 5


def looks_like_posting(text: str) -> bool:
    t = (text or "").strip()
    return paste.is_link(t) or (len(t) >= POSTING_CHARS and len([l for l in t.splitlines() if l.strip()]) >= POSTING_LINES)


def _on(host: str, dom: str) -> bool:
    """The domain itself or one under it: "notjobvite.com" is not jobvite.com."""
    return host == dom or host.endswith("." + dom)


def _looks_like_broken_link(t: str) -> bool:
    """One word starting with http(s)://. No regex over the whole paste, so a long one can't run slow."""
    return t[:8].lower().startswith(("http://", "https://")) and not any(c.isspace() for c in t)


def _site(url: str) -> tuple[str, bool]:
    try:
        u = urlparse(url)
    except ValueError:
        return "", False
    host = u.netloc.lower()
    for dom, ats in paste.LINK_ATS.items():
        if _on(host, dom):
            return SITES[ats], False
    # the host only: a word like "ukg" in a LinkedIn job's path is not an account site
    if ACCOUNT_HOSTS.search(host) or (_on(host, "jobvite.com") and "/apply" in u.path):
        return ("Workday" if "workday" in host else "their site"), True
    return "", False


def _words(slug: str) -> str:
    return " ".join(unquote(slug).replace("-", " ").replace("_", " ").split())


def from_link_words(url: str) -> dict:
    """Company, title and place from an account site's link alone (no fetch). Guesses, shown for checking."""
    u = urlparse(url)
    labels = [l for l in u.netloc.lower().split(".") if l not in GENERIC_LABELS]
    company = labels[0].replace("-", " ").title() if labels else ""
    parts = [p for p in u.path.split("/") if p]
    title = location = ""
    rest = parts[parts.index("job") + 1:] if "job" in parts else []
    if rest:
        title = _words(REQ_ID.sub("", rest[-1]))
        if len(rest) > 1:
            place = rest[0].split("-")
            location = (" ".join(place[:-1]) + ", " + place[-1]) if len(place) > 1 and re.fullmatch(r"[A-Z]{2}", place[-1]) \
                else _words(rest[0])
    elif parts:
        title = _words(REQ_ID.sub("", next((p for p in reversed(parts) if re.search(r"[A-Za-z]{3}", p)), "")))
    return {"company": company, "title": title, "location": location, "work_setting": paste._setting(location),
            "pay": "", "url": url, "description": ""}


def plan(by_hand: bool, site: str) -> list[dict]:
    steps = [{"t": "Save it to Roles", "note": "Starred, so it sits on your board", "cost": "free"},
             {"t": "Tailor your resume", "note": "From your base resume, for this posting", "cost": "AI"},
             {"t": "Write the cover letter", "note": "In your voice, from your notes", "cost": "AI"}]
    if by_hand:
        steps += [{"t": "Draft the form's answers", "note": f"{site} needs your own account, so you apply by hand",
                   "cost": "AI"},
                  {"t": "Put your kit together", "note": "Resume, letter and answers in one place", "cost": "free"}]
    else:
        steps += [{"t": f"Fill the {site} form" if site in SITES.values() else "Fill the application form", "note": "Every field, ready for you to check. You press Submit.",
                   "cost": "AI"},
                  {"t": "Check it", "note": "A last look at the answers before you send", "cost": "free"}]
    return steps


def _empty(note: str, site: str = "", url: str = "") -> dict:
    return {"mode": "need_text", "fields": {k: (url if k == "url" else "") for k in FIELDS}, "site": site,
            "by_hand": False, "applied": "", "fit": None, "know": [], "plan": [], "note": note, "key": ""}


def lead_applied(db, key: str) -> str:
    """Why a role you already have as a lead is done with ("" = it isn't): marked applied, or its application sent."""
    row = leads.get(db, key) if key else None
    if not row:
        return ""
    if (row.get("status") or "") == "applied":
        return "You marked this role applied"
    job = db.get(row["job_id"]) if row.get("job_id") else None
    if job and job.get("status") == "submitted":
        return f"You applied {(job.get('submitted_at') or '')[:10]}".strip()
    return ""


def read(db, settings, text: str, fetchers: dict | None = None, now: datetime | None = None, url: str = "") -> dict:
    """What Ask shows for a paste. mode: "read" (read from the source), "check" (guessed: shown as fields to check)
    or "need_text" (ask for the posting's text). Never raises on odd input."""
    from ..prefs import Prefs
    from ..rank import Applied, profile_terms, score
    now = now or datetime.now()
    t = (text or "").strip()
    note = ""
    if not paste.is_link(t) and _looks_like_broken_link(t):
        return _empty("That link doesn't look right. Check it, or paste the posting's text.")
    if paste.is_link(t):
        site, by_hand = _site(t)
        if demo.ON:
            sample = demo.SAMPLE_LINKS.get(t)
            if not sample:
                return _empty("The demo reads only its two sample links. In your own copy, paste any job link.", site, t)
            f, mode = dict(sample), "read"
            site, by_hand = _site(t)
        elif by_hand:
            f, mode, note = from_link_words(t), "check", CHECK_NOTE
        elif site:
            got = paste.from_link(t, fetchers)
            if not got:
                return _empty("That posting wasn't found on the board. It may have closed. Paste its text to keep it.",
                              site, t)
            f, mode = got, "read"
        else:
            return _empty(NEED_TEXT, "", t)
    else:
        f = paste.read(t)
        if not f.get("url") and paste.is_link(url):  # the link it was pasted for, when its text was asked for
            f["url"] = url
        site, by_hand = _site(f.get("url") or "")
        mode = "read" if f.get("company") and f.get("title") else "check"
        note = "" if mode == "read" else "Some of this couldn't be read: check it before you save."
    f = {k: (f.get(k) or "") for k in FIELDS}
    days = int(Prefs(settings.data_dir, settings.raw).data.get("reapply_after_days", 90) or 0)
    key = leads.key(f["company"], f["title"]) if f["company"] and f["title"] else ""
    applied = (Applied(db, days, now=now).same_role(f["company"], f["title"], f["url"]) if f["company"] else "") \
        or lead_applied(db, key)
    fit = round(score({"title": f["title"], "description": f["description"], "found_at": now.strftime("%Y-%m-%d %H:%M")},
                      settings.raw.get("search") or {}, profile_terms(settings.root), now=now), 1) if f["title"] else None
    know = [p["name"] for p in people.known_at(db, f["company"], limit=3, known_only=True)] if f["company"] else []
    return {"mode": mode, "fields": f, "site": site, "by_hand": by_hand, "applied": applied, "fit": fit, "know": know,
            "plan": [] if applied else plan(by_hand, site), "note": note,
            "key": key}


def progress(db, settings, key: str, running: bool, by_hand: bool) -> dict:
    """Where "Get it ready" has got to, from evidence only: the lead, its posting, the files, the job's status. The
    first step not done shows as running while a run is going; nothing is guessed from time."""
    from ..oneshot import slug_for
    lead = leads.get(db, key) or {}
    job = db.get(lead["job_id"]) if lead.get("job_id") else None
    folder = settings.data_dir / "applications" / slug_for(lead.get("company") or "")
    names = [p.name.lower() for p in folder.iterdir()] if folder.is_dir() else []
    status = (job or {}).get("status") or ""
    # a run can end prepped even when it set out to fill (a pasted role found only on an account site): that is ready
    kit = by_hand or status == "prepped"
    done = [bool(lead), bool(job), any("resume" in n for n in names), any("cover letter" in n for n in names),
            status in ("prepped", "filled", "submitted")]
    titles = ["Saved to Roles", "Found the posting", "Resume tailored", "Cover letter written",
              "Answers drafted" if by_hand else "Form filled"]
    first_open = next((i for i, d in enumerate(done) if not d), None)
    steps = [{"t": t, "state": "done" if d else ("running" if running and i == first_open else "waiting")}
             for i, (t, d) in enumerate(zip(titles, done))]
    href = "/job/" + quote(str(job["id"]), safe="") if job else ("/lead/" + quote(key, safe="") if lead else "")
    return {"steps": steps, "done": done[-1], "running": running, "href": href, "kit": kit,
            "cta": ("Open your kit" if kit else "Review and submit") if done[-1] else "Open the role"}

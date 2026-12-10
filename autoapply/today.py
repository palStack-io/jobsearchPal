"""Today's one next move (redesign, 2026-12-09).

Today leads with a single card: the one thing most worth doing now. It is chosen from what the page already computes
(nudges.compute's to-dos, the roles filled in and waiting, the coach's plan), first match wins:

  0. the interview or offer the greeting announces (pal.greeting's news; nudges hold a reply back for 12 hours);
  1. someone wrote back and is waiting on you (an interview, an offer, a recruiter): good news and open doors first;
  2. a role is filled in and waiting for your Submit;
  3. claim day or an appeal to read: the benefit steps that can't wait;
  4. the first step of the coach's plan;
  5. otherwise, new roles to look at.

Pure: no database, no clock. Copy follows VOICE.md (phrase bank: "Next move").
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

REPLY_KINDS = ("interview", "reply")   # nudges.py: an interview/offer invite, or a recruiter who wrote
URGENT_KINDS = ("claim", "appeal")     # benefits.py: claim day, a decision with an appeal deadline


@dataclass(frozen=True)
class NextMove:
    kind: str    # reply, submit, deadline, plan, roles
    title: str
    body: str
    cta: str
    href: str
    key: str = ""  # the To do row this move came from, if any: Today leaves it out of To do
    external: bool = False  # the link leaves the app (a compose window): open it in a new tab
    job: str = ""     # a coach step to apply: the job, so the card can offer Not for me (a decline)
    person: str = ""  # a coach step to reach out: the outreach row, so the card can offer I sent it and Not now


def _open(items: list[dict]) -> list[dict]:
    return [n for n in items if (n.get("state") or "open") == "open"]


def next_move(todo: list[dict], ready: list[dict], plan: list[dict], news: dict | None = None) -> NextMove:
    if news:
        about = "the offer" if news["kind"] == "offer" else "an interview"
        return NextMove("reply", f"Answer {news['who']} about {about}",
                        f"Good news first: {news['who']} wrote back. Open the email and answer from your own inbox.",
                        "Open the email", "/inbox", news.get("key") or "")
    todo = _open(todo)
    reply = next((n for n in todo if n.get("kind") in REPLY_KINDS), None)
    if reply:
        return NextMove("reply", reply["title"], reply.get("why") or "", "Open the email", "/inbox", reply.get("key") or "")
    if ready:
        j = ready[0]
        return NextMove("submit", f"Submit to {j['company']}",
                        f"{j['title']} is filled in and waiting for you. Nothing is sent until you press Submit.",
                        "Review and submit", "/job/" + quote(str(j["id"]), safe=""))
    urgent = next((n for n in todo if n.get("kind") in URGENT_KINDS), None)
    if urgent:
        return NextMove("deadline", urgent["title"], urgent.get("why") or "", "Open", "/dua", urgent.get("key") or "")
    p = next((p for p in plan if p.get("href")), None)  # a step with nowhere to go (no address yet) can't be the move
    if p:
        return NextMove("plan", p["title"], p.get("why") or "", p.get("cta") or "Open", p["href"],
                        external=bool(p.get("external")), job=p.get("job") or "", person=p.get("person") or "")
    return NextMove("roles", "Look at new roles",
                    "Start with the best few. The rest can wait.", "See roles", "/roles")


def still_open(key: str, states: dict, now: str) -> bool:
    """False once the person marked it done, or while a snooze runs (db.nudge_states(); now as "%Y-%m-%d %H:%M")."""
    st = states.get(key) or {}
    if st.get("state") == "done":
        return False
    return not (st.get("state") == "snoozed" and (st.get("until") or "") > now)

"""Ask's answer to one question: route it, resolve it from the person's record, and say where it came from. A miss
offers the closest kinds as chips and is kept on this computer (misses.py). No AI anywhere here."""
from __future__ import annotations

from datetime import datetime

from . import blocks as B
from . import misses
from .kinds import load
from .resolvers import RESOLVERS
from .router import route

MISS_SOURCE = "Not matched · kept on this computer to improve Ask · no AI used"


def _ask_form(phrasing: str) -> str:
    return phrasing[:1].upper() + phrasing[1:] + "?"


def answer(db, settings, question: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    q = (question or "").strip()[:500]
    kinds = {k.id: k for k in load()}
    r = route(q)
    if r.kind and r.kind in RESOLVERS:
        return {"q": q, "kind": r.kind,
                "blocks": RESOLVERS[r.kind](db, settings, q, now) + [B.source(f"{kinds[r.kind].source} · no AI used")]}
    misses.log(settings.data_dir, q, now)
    near = r.near or list(kinds)
    return {"q": q, "kind": None, "blocks": [B.verdict("Did you mean one of these?"),
                                            B.chips([_ask_form(kinds[k].phrasings[0]) for k in near if k in kinds]),
                                            B.source(MISS_SOURCE)]}

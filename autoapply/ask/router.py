"""Which kind a question is (no model, no embeddings, no trained weights), modelled on finPal's Ask router.

A question scores against each kind from three plain signals read from the kind files: an exact phrasing (EXACT),
the kind's keywords found in it (KEYWORD_EACH each, capped at KEYWORD_CAP), and word overlap with its closest
phrasing (up to OVERLAP_CAP). The best kind wins when it reaches ROUTE_MIN and leads the next by MARGIN; otherwise
`kind` is None and `near` holds the closest few, which Ask offers as "Did you mean" chips. The corpus test
(tests/fixtures/ask/corpus.json) is what says whether a change made routing better or worse.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from .kinds import Kind, load

ROUTE_MIN = 0.5
MARGIN = 0.1
NEAR_MIN = 0.25
EXACT = 1.0
KEYWORD_EACH, KEYWORD_CAP = 0.4, 0.8
OVERLAP_CAP = 0.4
#: Words too common to say anything about the kind.
STOP = frozenset("a an the i me my to at for of is are am do does did any anyone someone be this that with on in it "
                 "what which who how should can could you your so far".split())


#: "know / contacts / connections / refer / introduce ... at <company>": the people question whatever the company is
#: called (a long name dilutes the overlap, and "Best Match Recruiting" holds roles.best's keywords).
KNOW_AT = re.compile(r"\b(know|knows|contact|contacts|connection|connections|refer|referral|introduce|intro)\b.*\bat \S")
PEOPLE = "people.at_company"


class Route(NamedTuple):
    kind: str | None
    score: float
    near: list[str]


def normalise(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def _words(text: str) -> set[str]:
    return {w for w in normalise(text).split() if w not in STOP}


def _has(q: str, phrase: str) -> bool:
    return re.search(r"\b" + re.escape(normalise(phrase)) + r"\b", q) is not None


def score(question: str, kind: Kind) -> float:
    q = normalise(question)
    if any(q == normalise(p) for p in kind.phrasings):
        return EXACT
    s = min(KEYWORD_CAP, KEYWORD_EACH * sum(_has(q, k) for k in kind.keywords))
    qw = _words(q)
    if qw:
        best = max((len(qw & _words(p)) / len(qw | _words(p)) for p in kind.phrasings), default=0.0)
        s += OVERLAP_CAP * best
    return round(s, 4)


def route(question: str, kinds: list[Kind] | None = None) -> Route:
    ks = kinds or load()
    if KNOW_AT.search(normalise(question)) and any(k.id == PEOPLE for k in ks):
        return Route(PEOPLE, EXACT, [])
    ranked = sorted(((score(question, k), k.id) for k in ks), reverse=True)
    if not ranked:
        return Route(None, 0.0, [])
    (best, kid), nxt = ranked[0], (ranked[1][0] if len(ranked) > 1 else 0.0)
    if best >= ROUTE_MIN and best - nxt >= MARGIN:
        return Route(kid, best, [])
    return Route(None, best, [k for s, k in ranked if s >= NEAR_MIN][:3])

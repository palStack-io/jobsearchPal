"""Ask's rules router (2026-12-10): a question finds its kind from phrasings and keywords, never a model."""
import json
from pathlib import Path

import pytest

from autoapply.ask import kinds, router

CORPUS = json.loads((Path(__file__).parent / "fixtures" / "ask" / "corpus.json").read_text())


@pytest.mark.parametrize("kind,q", [(k, q) for k, qs in CORPUS.items() for q in qs])
def test_corpus_routes_to_its_kind(kind, q):
    r = router.route(q)
    assert r.kind == (None if kind == "none" else kind), (q, r)


def test_an_exact_phrasing_scores_one():
    r = router.route("Who should I follow up with?")
    assert r.kind == "followups.due" and r.score >= router.EXACT


def test_off_topic_offers_up_to_three_near_kinds():
    r = router.route("what is the weather like")
    assert r.kind is None and len(r.near) <= 3


def test_every_kind_has_phrasings_keywords_and_a_source():
    ks = kinds.load()
    assert {k.id for k in ks} == {"followups.due", "week.claim", "people.at_company", "roles.best"}
    for k in ks:
        assert len(k.phrasings) >= 8 and len(k.keywords) >= 4 and k.source


def test_normalise():
    assert router.normalise("  Who's at Harbor-AI, Inc.?! ") == "who s at harbor ai inc"


@pytest.mark.parametrize("q", ["who do I know at Harbor AI Partners, Inc.", "who do I know at Best Match Recruiting",
                               "any contacts at Ready Set Go Labs"])
def test_knowing_someone_at_a_company_wins_whatever_the_name(q):  # review: long or keyword-like names
    assert router.route(q).kind == "people.at_company"

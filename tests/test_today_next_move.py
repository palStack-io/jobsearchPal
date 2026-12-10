"""Today's one next move (redesign, 2026-12-09): the first rule that matches wins."""
from autoapply import today

INTERVIEW = {"key": "reply:1", "kind": "interview", "title": "Reply to Jordan Lee about the interview",
             "why": "They wrote yesterday. A short reply keeps it warm.", "about": "Harbor AI"}
RECRUITER = {"key": "reply:2", "kind": "reply", "title": "Reply to Sam Rivera", "why": "They wrote 3 days ago.",
             "about": "Tidewater Bank"}
CLAIM = {"key": "certify-2026-12-13", "kind": "claim", "title": "Request this week's benefit payment",
         "why": "Today is your claim day.", "about": "DUA"}
FOLLOWUP = {"key": "app:9", "kind": "application", "title": "Follow up on Quarry Labs", "why": "Applied 9 days ago.",
            "about": ""}
READY_A = {"id": "gh:a:1", "company": "Harbor AI", "title": "Senior Analytics Engineer"}
READY_B = {"id": "gh:b:2", "company": "Pinecrest", "title": "Staff Data Engineer"}
PLAN = [{"title": "Send Riley Chen a short note", "why": "Riley leads analytics at Brightwater.", "href": "/role/x"}]


def test_an_interview_reply_comes_first():
    m = today.next_move(todo=[FOLLOWUP, CLAIM, INTERVIEW], ready=[READY_A], plan=PLAN)
    assert (m.kind, m.title, m.cta, m.href) == ("reply", INTERVIEW["title"], "Open the email", "/inbox")
    assert m.body == INTERVIEW["why"]


def test_a_recruiter_reply_is_a_reply_too():
    m = today.next_move(todo=[RECRUITER], ready=[], plan=[])
    assert (m.kind, m.title) == ("reply", "Reply to Sam Rivera")


def test_a_ready_role_beats_a_deadline_and_the_plan():
    m = today.next_move(todo=[CLAIM, FOLLOWUP], ready=[READY_A, READY_B], plan=PLAN)
    assert (m.kind, m.title, m.cta, m.href) == ("submit", "Submit to Harbor AI", "Review and submit", "/job/gh%3Aa%3A1")
    assert m.body == "Senior Analytics Engineer is filled in and waiting for you. Nothing is sent until you press Submit."


def test_claim_day_beats_the_plan():
    m = today.next_move(todo=[FOLLOWUP, CLAIM], ready=[], plan=PLAN)
    assert (m.kind, m.title, m.cta, m.href) == ("deadline", CLAIM["title"], "Open", "/dua")


def test_the_plan_comes_next():
    m = today.next_move(todo=[FOLLOWUP], ready=[], plan=PLAN)
    assert (m.kind, m.title, m.body, m.href) == ("plan", PLAN[0]["title"], PLAN[0]["why"], "/role/x")


def test_otherwise_look_at_new_roles():
    m = today.next_move(todo=[], ready=[], plan=[])
    assert (m.kind, m.title, m.cta, m.href) == ("roles", "Look at new roles", "See roles", "/roles")
    assert m.body  # never an empty card


def test_snoozed_or_done_items_never_win():
    m = today.next_move(todo=[INTERVIEW | {"state": "snoozed"}, RECRUITER | {"state": "done"}], ready=[], plan=[])
    assert m.kind == "roles"


def test_fresh_good_news_comes_before_everything():
    """The greeting's interview (not a to-do yet: nudges wait 12 hours) is the next move, so the two never disagree."""
    m = today.next_move(todo=[RECRUITER, CLAIM], ready=[READY_A], plan=PLAN, news={"kind": "interview", "who": "Jordan Lee"})
    assert (m.kind, m.title, m.cta, m.href) == ("reply", "Answer Jordan Lee about an interview", "Open the email", "/inbox")
    m = today.next_move(todo=[], ready=[], plan=[], news={"kind": "offer", "who": "Harbor AI"})
    assert m.title == "Answer Harbor AI about the offer"


def test_a_move_from_the_to_do_list_names_its_row():
    """Today hides that row from To do, so the same thing is never said twice."""
    assert today.next_move(todo=[INTERVIEW], ready=[], plan=[]).key == INTERVIEW["key"]
    assert today.next_move(todo=[CLAIM], ready=[], plan=[]).key == CLAIM["key"]
    assert today.next_move(todo=[], ready=[READY_A], plan=[]).key == ""
    assert today.next_move(todo=[], ready=[], plan=[], news={"kind": "offer", "who": "X"}).key == ""


def test_news_names_its_key_and_skips_when_put_away():
    news = {"kind": "interview", "who": "Jordan Lee", "key": "k1"}
    assert today.next_move(todo=[], ready=[], plan=[], news=news).key == "k1"
    assert today.still_open("k1", {}, "2026-12-09 10:00")
    assert not today.still_open("k1", {"k1": {"state": "done"}}, "2026-12-09 10:00")
    assert not today.still_open("k1", {"k1": {"state": "snoozed", "until": "2026-12-12 10:00"}}, "2026-12-09 10:00")
    assert today.still_open("k1", {"k1": {"state": "snoozed", "until": "2026-12-08 10:00"}}, "2026-12-09 10:00")


def test_a_plan_step_without_a_link_is_not_the_next_move():
    m = today.next_move(todo=[], ready=[], plan=[{"title": "Reach out to Riley Chen", "why": "", "href": ""}])
    assert m.kind == "roles"
    m = today.next_move(todo=[], ready=[], plan=[{"title": "Reach out to Riley", "href": "https://mail.google.com/x",
                                                  "external": True}])
    assert m.kind == "plan" and m.external


def test_a_plan_step_carries_what_its_card_needs_to_close_it():
    """The coach's step on the card had no way to say done (2026-12-10): an apply step names its job (Not for me), a
    reach-out names its outreach row (I sent it, Not now)."""
    m = today.next_move(todo=[], ready=[], plan=[{"title": "Apply to Render", "href": "/job/gh%3Ar%3A1", "job": "gh:r:1"}])
    assert (m.job, m.person) == ("gh:r:1", "")
    m = today.next_move(todo=[], ready=[], plan=[{"title": "Reach out to Dana Wu", "href": "mailto:d", "person": "o:1"}])
    assert (m.job, m.person) == ("", "o:1")

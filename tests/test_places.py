"""The five places (redesign, 2026-12-09): one list, the same on the desktop rail and the phone tab bar."""
import pytest

from autoapply import places


def test_five_places_in_order():
    assert [(p.key, p.label, p.href) for p in places.PLACES] == [
        ("today", "Today", "/"), ("roles", "Roles", "/roles"), ("applied", "Applied", "/applied"),
        ("progress", "Progress", "/progress"), ("inbox", "Inbox", "/inbox")]


@pytest.mark.parametrize("nav,view,want", [
    ("dashboard", "", "today"), ("coach", "", "today"),
    ("leads", "", "roles"), ("leads", "inbox", "roles"), ("leads", "board", "roles"), ("leads", "applied", "applied"),
    ("stats", "", "progress"), ("skills", "", "progress"), ("work", "", "progress"), ("people", "", "progress"),
    ("emails", "", "inbox"),
    ("settings", "", ""), ("more", "", ""), ("", "", ""), ("unknown", "", "")])
def test_current_place(nav, view, want):
    assert places.current(nav, view) == want

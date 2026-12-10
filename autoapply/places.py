"""The five places of jobsearchPal (redesign, 2026-12-09).

One list, used by the desktop rail and the phone tab bar, so both always show the same words in the same order.
Everything else (Settings, Resume check, Letters, sync, theme, sign out) lives in the account menu.
"""
from __future__ import annotations

from typing import NamedTuple


class Place(NamedTuple):
    key: str
    label: str
    href: str


PLACES: tuple[Place, ...] = (
    Place("today", "Today", "/"),
    Place("roles", "Roles", "/roles"),
    Place("applied", "Applied", "/applied"),
    Place("progress", "Progress", "/progress"),
    Place("inbox", "Inbox", "/inbox"),
)

# A page's `nav` value (what each route already passes to its template) -> its place.
_BY_NAV = {"dashboard": "today", "coach": "today", "leads": "roles", "stats": "progress", "skills": "progress",
           "work": "progress", "people": "progress", "emails": "inbox"}


def current(nav: str, view: str = "") -> str:
    """The place a page belongs to, or "" for pages in the account menu (Settings, More) and unknown ones."""
    if nav == "leads" and view == "applied":
        return "applied"
    return _BY_NAV.get(nav, "")

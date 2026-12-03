"""Dates with no leading zero, the same on Windows (whose strftime has no %-d) as on Mac and Linux."""
import re
from datetime import date, datetime
from pathlib import Path

from autoapply.datefmt import nopad


def test_unpadded_day_month_and_hour():
    assert nopad(date(2026, 3, 5), "%b %-d, %Y") == "Mar 5, 2026"
    assert nopad(date(2026, 3, 5), "%a %-m/%-d") == "Thu 3/5"
    assert nopad(datetime(2026, 3, 5, 9, 7), "%-I:%M %p") == "9:07 AM"
    assert nopad(datetime(2026, 3, 5, 0, 30), "%-I:%M %p") == "12:30 AM"
    assert nopad(datetime(2026, 3, 5, 12, 0), "%-I %p") == "12 PM"
    assert nopad(datetime(2026, 12, 25, 21, 0), "%B %-d, %-I %p") == "December 25, 9 PM"


def test_a_literal_percent_stays():
    assert nopad(date(2026, 3, 5), "%-d%% done") == "5% done"


def test_plain_codes_pass_through():
    assert nopad(date(2026, 3, 5), "%Y-%m-%d") == "2026-03-05"


def test_no_platform_only_date_code_is_left():
    """%-d and friends raise ValueError on Windows: every use goes through nopad()."""
    root = Path(__file__).resolve().parent.parent / "autoapply"
    bad = []
    for p in [*root.rglob("*.py"), *root.rglob("*.html")]:
        if p.name == "datefmt.py":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            for m in re.finditer(r"%-[a-zA-Z]", line):
                if "nopad(" not in line[:m.start()]:
                    bad.append(f"{p.relative_to(root)}:{n}")
    assert not bad, bad

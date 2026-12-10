"""The schedule for the morning run and the evening check-in (`autoapply scheduler`), for every install: the Docker
scheduler service, and the desktop app's own process.

  DAILY_AT=06:30   local time (set TZ, e.g. America/New_York)
  DAILY_DAYS=1-5   ISO weekdays, Monday=1: "1-5", "1,3,5" or "1-7"

Catch-up (2026-12-02): a computer asleep or off at the run time runs the missed morning once when it starts or wakes,
if that is within CATCH_UP hours of it (no "morning" brief late at night). data/daily/.last-scheduled holds the last
scheduled morning started, so a morning never runs twice. Each run's output goes to data/cron.log.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

CATCH_UP = timedelta(hours=12)
POLL_S = 300  # wake up now and then so clock changes and sleep don't drift us


def parse_days(spec: str) -> set[int]:
    days: set[int] = set()
    for part in (spec or "1-5").split(","):
        a, _, b = part.strip().partition("-")
        days.update(range(int(a), int(b or a) + 1))
    return {d for d in days if 1 <= d <= 7}


def _at(day: datetime, at: str) -> datetime:
    h, m = (int(x) for x in at.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def next_run(now: datetime, at: str, days: set[int]) -> datetime:
    t = _at(now, at)
    if t <= now:
        t += timedelta(days=1)
    while t.isoweekday() not in days:
        t += timedelta(days=1)
    return t


def prev_run(now: datetime, at: str, days: set[int]) -> datetime | None:
    """The most recent scheduled morning at or before now (None with no run days)."""
    if not days:
        return None
    t = _at(now, at)
    if t > now:
        t -= timedelta(days=1)
    while t.isoweekday() not in days:
        t -= timedelta(days=1)
    return t


def evening_settings(root: Path) -> str | None:
    """The evening check-in time when the coach checks in (Settings > Daily run), else None. Read on every pass, so a
    new time applies without a restart."""
    try:
        d = json.loads((root / "data" / "settings.json").read_text())
    except (OSError, ValueError):
        return None
    if not d.get("coach_checks_in"):
        return None
    at = str(d.get("evening_at") or "")
    return at if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at) else "20:00"


def next_job(now: datetime, at: str, days: set[int], evening_at: str | None) -> tuple[datetime, str]:
    """The sooner of the next daily run and (when on) the next evening check-in. The evening command itself decides
    whether tomorrow is a search day."""
    t = (next_run(now, at, days), "daily")
    if evening_at:
        e = next_run(now, evening_at, set(range(1, 8)))
        if e < t[0]:
            t = (e, "evening")
    return t


def plan_changed(root: Path, now: datetime, at: str, days: set[int], t: datetime, kind: str) -> bool:
    """Whether the next job moved while waiting (the evening turned on or off, or its time changed)."""
    return next_job(now, at, days, evening_settings(root)) != (t, kind)


def _state(root: Path) -> Path:
    return root / "data" / "daily" / ".last-scheduled"


def last_started(root: Path) -> datetime | None:
    try:
        return datetime.fromisoformat(_state(root).read_text().strip())
    except (OSError, ValueError):
        return None


def mark_started(root: Path, slot: datetime):
    _state(root).parent.mkdir(parents=True, exist_ok=True)
    _state(root).write_text(slot.isoformat(timespec="minutes"))


def catch_up(root: Path, now: datetime, at: str, days: set[int]) -> datetime | None:
    """The missed scheduled morning to run now, or None."""
    slot = prev_run(now, at, days)
    if slot is None or now - slot > CATCH_UP:
        return None
    last = last_started(root)
    return slot if last is None or last < slot else None


def run_job(root: Path, kind: str):
    from .daily import self_command
    cmd = [*self_command(), "--config", str(root / "config.yaml")] + (["daily"] if kind == "daily" else ["evening", "--push"])
    (root / "data").mkdir(exist_ok=True)
    with open(root / "data" / "cron.log", "a") as log:
        subprocess.run(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)


def loop(root: Path, at: str, days: set[int], now=datetime.now, sleep=time.sleep, run=None, stop=lambda: False,
         say=lambda s: print(s, flush=True)):
    run = run or (lambda kind: run_job(root, kind))
    while not stop():
        slot = catch_up(root, now(), at, days)
        if slot:
            say(f"catching up the {slot:%a %H:%M} run")
            mark_started(root, slot)  # before running: a crash or restart mid-run never starts it twice
            run("daily")
            continue
        t, kind = next_job(now(), at, days, evening_settings(root))
        say(f"next {kind} run {t:%a %b} {t.day} {t:%H:%M}")
        while (left := (t - now()).total_seconds()) > 0:
            sleep(min(left, POLL_S))
            if stop():
                return  # the app is quitting: never run the job on the way out
            if plan_changed(root, now(), at, days, t, kind):
                break  # the evening was turned on or off, or its time changed: work out the next job again
        else:
            if kind == "daily":
                if last_started(root) and last_started(root) >= t:
                    continue
                mark_started(root, t)
            run(kind)


def main(root: Path | None = None):
    root = Path(root or Path.cwd())
    loop(root, os.environ.get("DAILY_AT", "06:30"), parse_days(os.environ.get("DAILY_DAYS", "1-5")))

"""The scheduler catches up a morning the computer slept through, once and never twice (desktop app Phase 1)."""
from datetime import datetime, timedelta

from autoapply import scheduler as sch

DAYS = sch.parse_days("1-5")
MON_0630 = datetime(2026, 12, 7, 6, 30)


def test_previous_slot_skips_the_weekend():
    assert sch.prev_run(datetime(2026, 12, 7, 9, 0), "06:30", DAYS) == MON_0630
    assert sch.prev_run(datetime(2026, 12, 7, 6, 0), "06:30", DAYS) == datetime(2026, 12, 4, 6, 30)  # Friday's
    assert sch.prev_run(datetime(2026, 12, 6, 12, 0), "06:30", DAYS) == datetime(2026, 12, 4, 6, 30)  # on Sunday


def test_asleep_through_the_run_time_catches_up_once(tmp_path):
    woke = MON_0630 + timedelta(hours=2)
    assert sch.catch_up(tmp_path, woke, "06:30", DAYS) == MON_0630
    sch.mark_started(tmp_path, MON_0630)
    assert sch.catch_up(tmp_path, woke, "06:30", DAYS) is None
    assert sch.catch_up(tmp_path, woke + timedelta(hours=3), "06:30", DAYS) is None  # restarted later the same day


def test_no_catch_up_long_after_the_slot(tmp_path):
    # Opened at 23:00: no "morning" brief at night; tomorrow's run comes as usual.
    assert sch.catch_up(tmp_path, MON_0630 + timedelta(hours=16, minutes=30), "06:30", DAYS) is None


def test_weekend_sleep_catches_up_friday_only_within_the_window(tmp_path):
    fri = datetime(2026, 12, 4, 6, 30)
    assert sch.catch_up(tmp_path, fri + timedelta(hours=5), "06:30", DAYS) == fri
    assert sch.catch_up(tmp_path, datetime(2026, 12, 6, 10, 0), "06:30", DAYS) is None  # Sunday: too late for Friday


def test_a_broken_state_file_is_treated_as_never_run(tmp_path):
    (tmp_path / "data" / "daily").mkdir(parents=True)
    (tmp_path / "data" / "daily" / ".last-scheduled").write_text("garbage")
    assert sch.catch_up(tmp_path, MON_0630 + timedelta(hours=1), "06:30", DAYS) == MON_0630


class Clock:
    def __init__(self, t):
        self.t = t

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += timedelta(seconds=s)


def test_the_loop_runs_a_missed_morning_once_then_waits_for_the_next(tmp_path):
    """Started two hours after a missed 6:30: one catch-up now, then the next run at Tuesday 6:30, never a second Monday."""
    clock = Clock(MON_0630 + timedelta(hours=2))
    ran = []
    sch.loop(tmp_path, "06:30", DAYS, now=clock.now, sleep=clock.sleep,
             run=lambda kind: ran.append((kind, clock.now())), stop=lambda: len(ran) >= 2)
    assert ran == [("daily", MON_0630 + timedelta(hours=2)), ("daily", datetime(2026, 12, 8, 6, 30))]


def test_waking_past_the_run_time_runs_it_once(tmp_path):
    """The computer sleeps from 6:00 to 8:00: the run happens on waking, and the state stops a second one."""
    clock = Clock(datetime(2026, 12, 7, 6, 0))
    ran = []

    slept = []

    def sleep(s):  # the first wait is the night's sleep: it ends at 8:00, past the run time
        clock.t += timedelta(hours=2) if not slept else timedelta(seconds=s)
        slept.append(s)

    sch.loop(tmp_path, "06:30", DAYS, now=clock.now, sleep=sleep,
             run=lambda kind: ran.append((kind, clock.now())), stop=lambda: len(ran) >= 2)
    assert ran[0] == ("daily", datetime(2026, 12, 7, 8, 0)) and ran[1][1] == datetime(2026, 12, 8, 6, 30)


def test_compose_runs_the_package_scheduler():
    from pathlib import Path
    import yaml
    compose = yaml.safe_load((Path(__file__).resolve().parent.parent / "docker-compose.yml").read_text())
    assert compose["services"]["scheduler"]["command"] == ["autoapply", "scheduler"]


def test_scheduler_runs_the_python_morning_run(tmp_path, monkeypatch):
    import subprocess
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw["cwd"])))
    sch.run_job(tmp_path, "daily")
    sch.run_job(tmp_path, "evening")
    assert calls[0][0][-1] == "daily" and calls[1][0][-2:] == ["evening", "--push"] and calls[0][1] == tmp_path
    assert (tmp_path / "data").is_dir()


def test_quitting_while_waiting_never_runs_the_job(tmp_path):
    """The desktop app quits during the wait (its stop flag is set while sleeping): the loop returns, nothing runs."""
    clock = Clock(datetime(2026, 12, 7, 6, 0))
    ran, quit_now = [], []

    def sleep(s):
        clock.t += timedelta(hours=1)  # past the 6:30 run time
        quit_now.append(True)

    sch.loop(tmp_path, "06:30", DAYS, now=clock.now, sleep=sleep, run=lambda kind: ran.append(kind),
             stop=lambda: bool(quit_now))
    assert ran == []

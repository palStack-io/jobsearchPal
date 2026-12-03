"""One morning run at a time, on every system (2026-12-02, desktop app Phase 1).

The lock is data/daily/.lock, the same file daily.sh used with flock(1), so the dashboard's "running now" line and an
older daily.sh still agree with it. On Mac and Linux it is a BSD flock (what flock(1) takes); on Windows it is a
one-byte msvcrt lock. Either way the system drops it when the holder exits, even after a crash.
"""
from __future__ import annotations

import contextlib
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt


def _try(f) -> bool:
    try:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _release(f):
    try:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_UN)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


@contextlib.contextmanager
def hold(path: Path):
    """Yields True while this process holds the lock, False when another run has it (nothing is waited for)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    try:
        got = _try(f)
        try:
            yield got
        finally:
            if got:
                _release(f)
    finally:
        f.close()


def held(path: Path) -> bool:
    """Whether a run holds the lock right now. A missing file means nobody ever ran."""
    if not path.exists():
        return False
    with open(path, "a+") as f:
        if _try(f):
            _release(f)
            return False
        return True




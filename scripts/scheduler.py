"""Kept so older compose files keep working: the scheduler is `autoapply scheduler` (autoapply/scheduler.py) since
2026-12-02, with catch-up for a morning the computer slept through."""
import sys
from pathlib import Path

from autoapply.scheduler import *  # noqa: F401,F403  (older code and tests import the schedule helpers from here)
from autoapply.scheduler import main

if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parent.parent))

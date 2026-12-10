"""Questions Ask could not place, kept on this computer (data/ask-misses.jsonl) so the kinds can grow. Question text
and time only; nothing is sent anywhere. Lines older than KEEP_DAYS are dropped on each write."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

FILE = "ask-misses.jsonl"
KEEP_DAYS = 90


def log(data_dir: Path, question: str, now: datetime) -> None:
    p = Path(data_dir) / FILE
    cutoff = now - timedelta(days=KEEP_DAYS)
    kept = []
    if p.exists():
        for line in p.read_text().splitlines():
            try:
                if datetime.fromisoformat(json.loads(line)["at"]) >= cutoff:
                    kept.append(line)
            except (ValueError, KeyError, TypeError):
                continue
    kept.append(json.dumps({"at": now.isoformat(timespec="seconds"), "q": (question or "")[:300]}))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(kept) + "\n")

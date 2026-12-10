"""The question kinds Ask knows: one reviewed JSON file each (id, phrasings, keywords, source)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "kinds"


@dataclass(frozen=True)
class Kind:
    id: str
    phrasings: tuple[str, ...]
    keywords: tuple[str, ...]
    source: str


@lru_cache(maxsize=1)
def _load() -> tuple[Kind, ...]:
    out = []
    for p in sorted(DIR.glob("*.json")):
        d = json.loads(p.read_text())
        out.append(Kind(d["id"], tuple(d["phrasings"]), tuple(d["keywords"]), d["source"]))
    return tuple(out)


def load() -> list[Kind]:
    return list(_load())

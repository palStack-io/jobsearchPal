"""The pieces an Ask answer is made of. Plain dicts, so the route returns them as JSON and the drawer draws them
with textContent only."""
from __future__ import annotations


def verdict(text: str) -> dict:
    return {"t": "verdict", "text": text}


def rows(items: list[dict]) -> dict:
    """items: {"a": main text, "b": second line, "href": a site path, "go": the link's words}."""
    return {"t": "rows", "rows": [{"a": i.get("a", ""), "b": i.get("b", ""), "href": i.get("href", ""),
                                   "go": i.get("go", "")} for i in items]}


def ring(done: int, floor: int, line: str) -> dict:
    return {"t": "ring", "done": done, "floor": floor, "line": line}


def chips(items: list[str]) -> dict:
    return {"t": "chips", "items": items}


def source(text: str) -> dict:
    return {"t": "source", "text": text}

"""A small Sankey layout, drawn on the server as SVG (2026-12-10, Progress > Where your applications went).

Columns of nodes, each node as tall as its value; a band per link, as wide as its value, leaving its source and
arriving at its target in column order so bands never cross inside a node. No library, no JavaScript."""
from __future__ import annotations

LABEL_W = 130   # room to the right of the last column for its labels
NODE_W = 10
GAP = 16        # between nodes in one column
FILL = 0.82
LABEL_GAP = 40  # a label is two lines (count, name): this much between their middles in one column     # the tallest column uses this share of the height; the rest is gaps and air


def layout(cols: list[list[str]], links: list[tuple[str, str, int]], names: dict[str, str],
           width: int = 960, height: int = 300) -> dict:
    keys = {k for a, b, _ in links for k in (a, b)}
    cols = [[k for k in c if k in keys] for c in cols]
    cols = [c for c in cols if c]
    value = {k: max(sum(v for a, b, v in links if b == k), sum(v for a, b, v in links if a == k)) for k in keys}
    if not cols:
        return {"nodes": [], "links": [], "width": width, "height": height}
    tallest = max(sum(value[k] for k in c) for c in cols) or 1
    most_gaps = max(len(c) - 1 for c in cols)
    scale = min(height * FILL / tallest, (height - most_gaps * GAP) / tallest)
    step = (width - LABEL_W - NODE_W) / max(len(cols) - 1, 1)
    node: dict[str, dict] = {}
    for ci, c in enumerate(cols):
        total = sum(value[k] * scale for k in c) + (len(c) - 1) * GAP
        y = (height - total) / 2
        for k in c:
            h = max(value[k] * scale, 2)
            node[k] = {"key": k, "name": names.get(k, k), "value": value[k], "x": round(ci * step, 1), "y": round(y, 1),
                       "left": round(100 * (ci * step + NODE_W) / width, 2), "mid": round(y + h / 2, 1),
                       "w": NODE_W, "h": round(h, 1), "col": ci, "out": 0.0, "in": 0.0}
            y += value[k] * scale + GAP
    order = {k: i for c in cols for i, k in enumerate(c)}
    bands = []
    for a, b, v in sorted(links, key=lambda l: (order[l[0]], order[l[1]])):
        p, q, w = node[a], node[b], v * scale
        y0, y1 = p["y"] + p["out"] + w / 2, q["y"] + q["in"] + w / 2
        p["out"] += w
        q["in"] += w
        x0, x1 = p["x"] + NODE_W, q["x"]
        m = (x0 + x1) / 2
        t0, t1, h = y0 - w / 2, y1 - w / 2, max(w, 1)
        # A filled shape, not a thick stroke: strokes overlap where they curve and leave dark seams.
        bands.append({"src": a, "dst": b, "value": v, "width": round(h, 1),
                      "path": (f"M{x0:.1f},{t0:.1f}C{m:.1f},{t0:.1f} {m:.1f},{t1:.1f} {x1:.1f},{t1:.1f}"
                               f"L{x1:.1f},{t1 + h:.1f}C{m:.1f},{t1 + h:.1f} {m:.1f},{t0 + h:.1f} {x0:.1f},{t0 + h:.1f}Z")})
    for ci in range(len(cols)):  # labels in one column keep LABEL_GAP apart, nudged down then back inside the box
        col = sorted((n for n in node.values() if n["col"] == ci), key=lambda n: n["mid"])
        y = LABEL_GAP / 2 - LABEL_GAP
        for n in col:
            y = max(n["mid"], y + LABEL_GAP)
            n["label_y"] = y
        over = col[-1]["label_y"] - (height - LABEL_GAP / 2) if col else 0
        if over > 0:
            for n in col:
                n["label_y"] -= over
            for a_, b_ in zip(col[::-1][1:], col[::-1]):
                a_["label_y"] = min(a_["label_y"], b_["label_y"] - LABEL_GAP)
        for n in col:
            n["label_y"] = round(n["label_y"], 1)
    for n in node.values():
        n.pop("out"), n.pop("in")
    return {"nodes": list(node.values()), "links": bands, "width": width, "height": height}

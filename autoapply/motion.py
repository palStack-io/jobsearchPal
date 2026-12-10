"""palstack-motion-kit's tokens as CSS variables (redesign, 2026-12-09).

The kit is React-first: its provider writes the --mk-* variables that motion.css reads. jobsearchPal renders pages on the
server, so this module does the same job from the kit's own motion-tokens.json (vendored by scripts/vendor-motion-kit.sh),
mirroring the kit's src/web/tokens.ts. No value is copied by hand: a kit update is a re-vendor plus a KIT_VERSION bump.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

KIT_VERSION = "0.1.0"
TOKENS = Path(__file__).parent / "static" / "vendor" / "palstack-motion-kit" / KIT_VERSION / "motion-tokens.json"


def _num(x) -> str:
    """A number the way JavaScript prints it (1.0 -> "1"), so the CSS matches the kit's own output."""
    return str(int(x)) if float(x).is_integer() else str(x)


def _bezier(a: list) -> str:
    return "cubic-bezier(" + ",".join(_num(x) for x in a) + ")"


@lru_cache(maxsize=1)
def css_vars() -> str:
    """Every kit token as `--mk-name:value;`, for the page's :root rule."""
    t = json.loads(TOKENS.read_text())
    d, e, m, depth = t["duration"], t["easing"], t["moves"], t["depth"]
    v = {
        "--mk-fast": f"{d['fast']}ms", "--mk-base": f"{d['base']}ms", "--mk-slow": f"{d['slow']}ms",
        "--mk-celebrate": f"{d['celebrate']}ms",
        "--mk-ease": _bezier(e["standard"]), "--mk-ease-enter": _bezier(e["enter"]),
        "--mk-ease-spring": _bezier(e["spring"]), "--mk-ease-send": _bezier(e["send"]),
        "--mk-persp": f"{_num(depth['perspective'])}px", "--mk-tilt": f"{_num(depth['maxTilt'])}deg",
        "--mk-stagger": f"{t['stagger']['step']}ms", "--mk-press": _num(m["lift"]["pressScale"]),
        "--mk-reduced": f"{t['reduced']['fade']}ms",
        "--mk-rise-y": f"{_num(m['rise']['y'])}px", "--mk-rise-z": f"{_num(m['rise']['z'])}px",
        "--mk-rise-tilt": f"{_num(m['rise']['tilt'])}deg",
        "--mk-sheet-y": f"{_num(m['sheet']['y'])}px", "--mk-sheet-z": f"{_num(m['sheet']['z'])}px",
        "--mk-sheet-tilt": f"{_num(m['sheet']['tilt'])}deg",
        "--mk-pop-dur": f"{m['pop']['duration']}ms", "--mk-fill-dur": f"{m['fill']['duration']}ms",
        "--mk-flip-dur": f"{m['flip']['duration']}ms", "--mk-spin": f"{m['spin']['duration']}ms",
        "--mk-image-fade": f"{t['image']['fade']}ms",
    }
    for name, s in depth["shadow"].items():
        v[f"--mk-shadow-{name}"] = (f"0 {_num(s['y'])}px {_num(s['blur'])}px {_num(s['spread'])}px "
                                    f"rgba(var(--mk-shadow-rgb), {_num(s['alpha'])})")
    for name, lvl in depth["levels"].items():
        v[f"--mk-depth-{name}-y"] = f"{_num(lvl['lift'])}px"
        v[f"--mk-depth-{name}-scale"] = _num(lvl["scale"])
    return "".join(f"{k}:{val};" for k, val in v.items())

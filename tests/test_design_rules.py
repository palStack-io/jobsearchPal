"""The house design standard, held on the templates (polish pass, 2026-12-10): sizes on the Figtree scale, one family,
and secondary text that stays readable (4.5:1) on every surface it sits on, light and dark."""
import re
from pathlib import Path

import pytest

T = Path(__file__).resolve().parents[1] / "autoapply" / "templates"
SCALE = {12, 13, 14, 16, 18, 22, 28, 34}
EMAILS = {"brief_email.html"}  # email clients get their own sizes; the standard is for the app's pages


def _app_templates():
    return [p for p in sorted(T.glob("*.html")) if p.name not in EMAILS]


def test_every_font_size_is_on_the_scale():
    off = [f"{p.name}: {m.group(0)}" for p in _app_templates()
           for m in re.finditer(r"font-size:\s*(\d+(?:\.\d+)?)px", p.read_text()) if float(m.group(1)) not in SCALE]
    assert off == []


def _tokens(block: str) -> dict:
    return dict(re.findall(r"(--[a-z0-9-]+):(#[0-9a-fA-F]{6})", block))


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _lum(rgb):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _themes():
    css = (T / "base.html").read_text()
    light = _tokens(css[css.index(":root{color-scheme:light"):css.index("@media (prefers-color-scheme:dark)")])
    dark = _tokens(css[css.index(':root[data-theme="dark"]'):][:2000])
    return {"light": light, "dark": {**light, **dark}}


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("ink", ["--ink-2", "--ink-3"])
def test_secondary_text_reads_on_every_surface(theme, ink):
    t = _themes()[theme]
    grounds = {k: _hex(t[k]) for k in ("--bg", "--surface", "--surface-2", "--surface-3") if k in t}
    if theme == "light":  # Today's header: the date line sits on the sunrise gradient, darkest at its foot
        grounds["sunrise"] = _hex(re.search(r"--hz-sky-1:(#[0-9a-fA-F]{6})", (T / "_horizon.html").read_text()).group(1))
    low = {k: round(_ratio(_hex(t[ink]), g), 2) for k, g in grounds.items() if _ratio(_hex(t[ink]), g) < 4.5}
    assert low == {}


def test_muted_avatars_use_colour_not_opacity():
    # Opacity faded the letter to 3:1; the shortlist's avatars say "not ready yet" with a quieter colour instead.
    css = (T / "index.html").read_text()
    assert not re.search(r"\.todo-av\{[^}]*opacity", css)
    assert re.search(r"\.avatar\.todo-av\{[^}]*color:var\(--ink-3\)", css)


def test_one_family_no_serif():
    serif = [p.name for p in _app_templates() if re.search(r"font-family:[^;}\"]*(Georgia|Times)", p.read_text())]
    assert serif == []


def test_code_keeps_a_reading_line_height():
    # A font shorthand without a line-height resets it to normal (1.2), so wrapped commands sat cramped.
    rule = re.search(r"\ncode\{font:([^;]+);", (T / "base.html").read_text()).group(1)
    assert re.match(r"14px/1\.5 ", rule)


def test_guide_kit_text_sits_on_the_scale():
    # palstack-guide-kit 0.2.0 takes its text sizes from the host; unset, its tips and Hide this list were 15px.
    css = (T / "base.html").read_text()
    sizes = dict(re.findall(r"(--pg-t-[a-z]+):(\d+)px", css))
    assert set(sizes) == {"--pg-t-label", "--pg-t-small", "--pg-t-body", "--pg-t-heading", "--pg-t-title"}
    assert all(int(v) in SCALE for v in sizes.values())

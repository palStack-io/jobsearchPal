"""Draws the menu bar icons (macOS template images: black on clear, tinted by the system for light and dark bars).

The shape is jobsearchPal's sunrise mark (packaging/icon-512.png): a half sun on the horizon with three rays.
- ready: the whole mark;
- working: the sun without its rays, one ray drawn as a short arc going round (a run is going);
- needs: the whole mark with a dot at the top right (finish setup).

Windows has no template images, so its tray gets the mark in colour (win-<state>.png, 64 px): the sun and horizon on
the green rounded square, the same three states.

Run once when the shape changes: `python packaging/make_icons.py`. Writes autoapply/static/menubar/<state>.png (20 px)
and <state>@2x.png (40 px; rumps draws the menu bar icon at 20 points, so the app uses this one), and Send to Pal's
extension/icon16.png, icon48.png and icon128.png (the Windows colour mark). Needs Pillow (a build tool only; the app reads the PNGs).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "autoapply" / "static" / "menubar"
EXT = Path(__file__).resolve().parent.parent / "extension"
S = 320  # drawn large, then scaled down for smooth edges (20 px x 16)


GREEN, SUN, HORIZON, DOT = (0x22, 0x50, 0x4A, 255), (0xF2, 0xB5, 0x44, 255), (0xD7, 0xE6, 0xE1, 255), (0xE8, 0x6A, 0x3A, 255)


def _mark(d: ImageDraw.ImageDraw, rays: bool, dot: bool, arc: bool, color: bool = False) -> None:
    k = S / 512  # the mark's own coordinates (512 grid)
    ink = SUN if color else (0, 0, 0, 255)
    # horizon: a rounded bar
    d.rounded_rectangle([126 * k, 310 * k, 386 * k, 334 * k], radius=12 * k, fill=HORIZON if color else ink)
    # half sun sitting on it
    d.pieslice([164 * k, 230 * k, 348 * k, 414 * k], 180, 360, fill=ink)
    w = round(22 * k)
    if rays:
        d.line([256 * k, 172 * k, 256 * k, 200 * k], fill=ink, width=w)
        d.line([186 * k, 200 * k, 206 * k, 220 * k], fill=ink, width=w)
        d.line([326 * k, 200 * k, 306 * k, 220 * k], fill=ink, width=w)
        for x, y in ((256, 172), (256, 200), (186, 200), (206, 220), (326, 200), (306, 220)):
            r = w / 2
            d.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], fill=ink)
    if arc:
        d.arc([150 * k, 130 * k, 362 * k, 342 * k], 200, 300, fill=ink, width=w)
    if dot:
        r = 36 * k
        cx, cy = 394 * k, 150 * k
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=DOT if color else ink)


def draw(rays=True, dot=False, arc=False) -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _mark(ImageDraw.Draw(im), rays, dot, arc)
    return im


STATES = {"ready": {}, "working": {"rays": False, "arc": True}, "needs": {"dot": True}}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ims = {name: draw(**kw) for name, kw in STATES.items()}
    # one square crop for every state (the mark sits low in its 512 square), so the icon never shifts between states
    boxes = [im.getbbox() for im in ims.values()]
    left, t = min(b[0] for b in boxes), min(b[1] for b in boxes)
    r, b_ = max(b[2] for b in boxes), max(b[3] for b in boxes)
    side = max(r - left, b_ - t) + S // 16
    cx, cy = (left + r) / 2, (t + b_) / 2
    sq = (round(cx - side / 2), round(cy - side / 2), round(cx + side / 2), round(cy + side / 2))
    for name, im in ims.items():
        big = im.crop(sq)
        big.resize((40, 40), Image.LANCZOS).save(OUT / f"{name}@2x.png", optimize=True)
        big.resize((20, 20), Image.LANCZOS).save(OUT / f"{name}.png", optimize=True)
    for name, kw in STATES.items():  # Windows: in colour on the green square, the mark filling most of it
        _on_square(sq, kw).resize((64, 64), Image.LANCZOS).save(OUT / f"win-{name}.png", optimize=True)
    # Send to Pal's toolbar and store icon: the same coloured mark, so a browser shows jobsearchPal's sun.
    for px in (16, 48, 128):
        _on_square(sq, {}).resize((px, px), Image.LANCZOS).save(EXT / f"icon{px}.png", optimize=True)
    print("wrote", sorted(p.name for p in OUT.iterdir()), "and extension/icon16, 48, 128")


def _on_square(sq, kw) -> Image.Image:
    """The mark in colour on the green rounded square, filling most of it (S x S)."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _mark(ImageDraw.Draw(layer), color=True, **{"rays": True, "dot": False, "arc": False, **kw})
    mark = layer.crop(sq)  # the same crop as the Mac icons, so the states line up
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, S - 1, S - 1], radius=S // 5, fill=GREEN)
    inner = round(S * 0.86)
    im.alpha_composite(mark.resize((inner, inner), Image.LANCZOS), ((S - inner) // 2, (S - inner) // 2))
    return im


if __name__ == "__main__":
    main()

"""Make a PDF from the app's own .docx files in plain Python: no LibreOffice, no new dependencies.

The resumes and cover letters the app writes use a small set of Word features (paragraphs and their styles, spacing,
the bullet list, rules and shaded bands, tabs, line breaks, bold, italic, colour and size, in Cambria). This lays them
out the way LibreOffice does: on 72 test files, the same page count, the same text on every line, each line within
1 pt (spec "Spike (e)", 2026-12-02). Fonts: Caladea 1.002, the open twin of Cambria with the same widths (Apache 2.0,
bundled in fonts/, the same files LibreOffice ships).

Anything outside that set is refused, never guessed: `check()` names it and `docs.to_pdf` hands the file to
LibreOffice. That is an allowlist on purpose: a feature we don't draw (a field, all caps, a page break) would otherwise
leave a PDF that silently differs from the .docx.
"""
from __future__ import annotations

import hashlib
import math
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from lxml import etree

from .ttf import Font

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
FONT_DIR = Path(__file__).parent / "fonts"
FAMILIES = {"cambria": "Caladea", "caladea": "Caladea"}  # Word name -> the bundled open font with the same metrics
STYLE_FILE = {(False, False): "Regular", (True, False): "Bold", (False, True): "Italic", (True, True): "BoldItalic"}
# LibreOffice draws Word's Symbol bullet with OpenSymbol: the bullet line takes OpenSymbol's Windows ascent and
# descent (units per em 2048), and its dot is about 1.52 times Caladea's. We draw Caladea's dot, scaled to match.
BULLET_ASC, BULLET_DESC = 1897 / 2048, 641 / 2048
BULLET_SCALE, BULLET_DX, BULLET_DY = 1.517, -0.17, 0.083  # size, then x and baseline shifts in ems of the text size
BULLET_TEXT = {"", "•", ""}


# One parser for every part of the .docx: a person's own upload goes through here, so no entities, DTDs or network.
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


def _xml(data: bytes):
    root = etree.fromstring(data, _PARSER)
    if root.getroottree().docinfo.internalDTD is not None:
        raise etree.XMLSyntaxError("a DTD inside a Word part", None, 0, 0)
    return root


class Unsupported(Exception):
    """The .docx uses something this module does not draw. `reasons` names each part, in plain words."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


# ---------- what may appear (anything else: Unsupported) ----------

_IGNORED_ATTRS = re.compile(r"^(rsid\w*|space|Ignorable|paraId|textId)$")
_HEX = re.compile(r"^[0-9A-Fa-f]{6}$")
_ON = {None, "1", "true", "on", "0", "false", "off"}
CHILDREN = {
    "body": {"p", "sectPr", "bookmarkStart", "bookmarkEnd"},
    "p": {"pPr", "r", "proofErr", "bookmarkStart", "bookmarkEnd"},
    "pPr": {"pStyle", "spacing", "ind", "jc", "keepNext", "keepLines", "widowControl", "numPr", "tabs", "pBdr", "shd",
            "contextualSpacing", "rPr"},
    "pBdr": {"bottom", "left"},
    "tabs": {"tab"},
    "numPr": {"ilvl", "numId"},
    "r": {"rPr", "t", "tab", "br", "lastRenderedPageBreak"},
    "rPr": {"rStyle", "rFonts", "b", "bCs", "i", "iCs", "sz", "szCs", "color", "lang", "noProof"},
    "sectPr": {"pgSz", "pgMar", "cols", "docGrid"},
}
LEAVES = {"pStyle", "spacing", "ind", "jc", "keepNext", "keepLines", "widowControl", "ilvl", "numId", "tab", "bottom",
          "left", "shd", "contextualSpacing", "rStyle", "rFonts", "b", "bCs", "i", "iCs", "sz", "szCs", "color", "lang",
          "noProof", "t", "br", "lastRenderedPageBreak", "pgSz", "pgMar", "cols", "docGrid", "proofErr",
          "bookmarkStart", "bookmarkEnd"}
ATTRS = {  # element -> {attribute: allowed values (None = any)}
    "spacing": {"before": None, "after": None, "line": None, "lineRule": {"auto", "exact", "atLeast"}},
    "ind": {"left": None, "right": None, "hanging": None, "firstLine": None},
    "jc": {"val": {"left", "start"}},
    "tab": {"val": {"left", "right", "end", "start", "clear"}, "pos": None, "leader": {"none"}},
    "bottom": {"val": {"single"}, "sz": None, "space": None, "color": None},
    "left": {"val": {"single"}, "sz": None, "space": None, "color": None},
    "shd": {"val": {"clear"}, "color": {"auto"}, "fill": None},
    "br": {"type": {"textWrapping"}},
    "rFonts": {"ascii": None, "hAnsi": None, "eastAsia": None, "cs": None, "asciiTheme": None, "hAnsiTheme": None,
               "eastAsiaTheme": None, "cstheme": None, "hint": None},
    "color": {"val": None},
    "cols": {"space": None, "num": {"1"}},
    "pgSz": {"w": None, "h": None, "orient": {"portrait"}},
    "pgMar": {"top": None, "bottom": None, "left": None, "right": None, "header": None, "footer": None, "gutter": {"0"}},
    "docGrid": {"linePitch": None, "type": {"default"}},
    "lang": {"val": None, "eastAsia": None, "bidi": None},
    "pStyle": {"val": None}, "rStyle": {"val": None}, "ilvl": {"val": None}, "numId": {"val": None},
    "sz": {"val": None}, "szCs": {"val": None},
    "b": {"val": _ON}, "bCs": {"val": _ON}, "i": {"val": _ON}, "iCs": {"val": _ON}, "keepNext": {"val": _ON},
    "keepLines": {"val": _ON}, "widowControl": {"val": _ON}, "contextualSpacing": {"val": _ON},
    "proofErr": {"type": None}, "bookmarkStart": {"id": None, "name": None}, "bookmarkEnd": {"id": None},
}
_PLAIN_NAMES = {"tbl": "a table", "sdt": "a content control", "drawing": "a picture", "pict": "a picture",
                "hyperlink": "a link", "fldSimple": "a field", "fldChar": "a field", "instrText": "a field",
                "ins": "tracked changes", "del": "tracked changes", "caps": "all caps", "smallCaps": "small caps",
                "u": "underlining", "strike": "struck-through text", "highlight": "highlighting", "sym": "a symbol",
                "noBreakHyphen": "a non-breaking hyphen", "softHyphen": "a soft hyphen", "headerReference": "a header",
                "footerReference": "a footer", "footnoteReference": "a footnote", "smartTag": "a smart tag",
                "commentRangeStart": "a comment", "commentReference": "a comment", "object": "an embedded object",
                "vertAlign": "superscript or subscript", "spacing": "letter spacing", "titlePg": "a first-page header",
                "pageBreakBefore": "a page break", "framePr": "a frame", "textDirection": "vertical text"}


def _ln(tag) -> str:
    return tag.split("}")[1] if isinstance(tag, str) and "}" in tag else str(tag)


def _plain(name: str) -> str:
    return _PLAIN_NAMES.get(name, f"Word's {name}")


def _check_tree(el, reasons: set[str]):
    """Every child and attribute under `el` must be in the lists above."""
    for ch in el:
        if not isinstance(ch.tag, str):
            continue  # comments, processing instructions
        name, parent = _ln(ch.tag), _ln(el.tag)
        if parent in CHILDREN and name not in CHILDREN[parent]:
            if name == "br" or (parent == "rPr" and name == "spacing"):
                reasons.add(_plain("spacing") if name == "spacing" else "a page break")
            elif name == "sectPr":
                reasons.add("more than one section")
            else:
                reasons.add(_plain(name))
            continue
        for a, v in ch.attrib.items():
            an = _ln(a)
            if _IGNORED_ATTRS.match(an):
                continue
            allowed = ATTRS.get(name, {})
            if an not in allowed or (allowed[an] is not None and v not in allowed[an]):
                reasons.add("a page break" if name == "br" else "centred or justified text" if name == "jc"
                            else f"{_plain(name)} setting ({an}={v})")
        if name == "color" and ch.get(W + "val") not in (None, "auto") and not _HEX.match(ch.get(W + "val", "")):
            reasons.add(f"a colour named {ch.get(W + 'val')}")
        if name == "shd" and ch.get(W + "fill") not in (None, "auto") and not _HEX.match(ch.get(W + "fill", "")):
            reasons.add("a theme-coloured band")
        if name not in LEAVES or len(ch):
            if name in LEAVES and len(ch):
                reasons.add(_plain(name))
            else:
                _check_tree(ch, reasons)


# ---------- reading the .docx ----------

def _tw(v) -> float:
    return int(v) / 20.0


def _attr(el, name, default=None):
    return default if el is None else el.get(W + name, default)


def _rgb(hexv: str) -> tuple[float, float, float]:
    return tuple(int(hexv[i: i + 2], 16) / 255 for i in (0, 2, 4))


@dataclass
class Run:
    text: str
    font: str
    size: float
    bold: bool
    italic: bool
    color: tuple


@dataclass
class Para:
    runs: list
    style: str = ""
    before: float = 0.0
    after: float = 0.0
    line: float = 1.0
    rule: str = "auto"
    left: float = 0.0
    right: float = 0.0
    first: float = 0.0  # negative: hanging
    contextual: bool = False
    bullet: bool = False
    tabs: list = field(default_factory=list)  # (position pt, alignment)
    bottom: tuple | None = None  # (width pt, space pt, colour)
    leftbar: tuple | None = None
    shade: tuple | None = None


class Doc:
    def __init__(self, path: Path):
        z = zipfile.ZipFile(path)
        names = set(z.namelist())
        self.doc = _xml(z.read("word/document.xml"))
        self.styles = _xml(z.read("word/styles.xml"))
        self.numbering = _xml(z.read("word/numbering.xml")) if "word/numbering.xml" in names else None
        self.theme = {}
        if "word/theme/theme1.xml" in names:
            t = _xml(z.read("word/theme/theme1.xml"))
            for kind in ("major", "minor"):
                lat = t.find(f".//{A}{kind}Font/{A}latin")
                if lat is not None:
                    self.theme[kind] = lat.get("typeface")
        settings = _xml(z.read("word/settings.xml")) if "word/settings.xml" in names else None
        self.default_tab = _tw(_attr(settings.find(W + "defaultTabStop") if settings is not None else None, "val", 720))
        self.by_id = {s.get(W + "styleId"): s for s in self.styles.findall(W + "style")}
        self.body = self.doc.find(W + "body")

    # ---- the allowlist ----
    def check(self) -> list[str]:
        reasons: set[str] = set()
        if self.body is None or self.body.find(W + "sectPr") is None:
            return ["no page settings"]
        _check_tree(self.body, reasons)
        used = {self._default_style()}
        for e in self.body.iter(W + "pStyle", W + "rStyle"):
            used.add(_attr(e, "val"))
        dd = self.styles.find(f"{W}docDefaults")
        for layer in (dd.find(f"{W}rPrDefault/{W}rPr") if dd is not None else None,
                      dd.find(f"{W}pPrDefault/{W}pPr") if dd is not None else None):
            if layer is not None:
                _check_tree(_as_parent(layer), reasons)
        for sid in used:
            if sid not in self.by_id and sid != "Normal":
                reasons.add(f"a missing style ({sid})")
            for s in self._chain(sid):
                for part in ("pPr", "rPr"):
                    layer = s.find(W + part)
                    if layer is not None:
                        _check_tree(_as_parent(layer), reasons)
        for p in self.body.iter(W + "p"):
            num = self._numpr(p)
            if num is not None and not self._is_bullet(num):
                reasons.add("a numbered list")
        fonts, chars = set(), set()
        for para in self.paras():
            for r in para.runs:
                fonts.add(r.font)
                chars.update(r.text)
        for f in sorted(fonts):
            if f.lower() not in FAMILIES:
                reasons.add(f"the font {f}")
        if not reasons:
            missing = sorted({c for c in chars - {"\t", "\n"} if not _font("Caladea", False, False).has(c)})
            if missing:
                reasons.add("characters the bundled font lacks (" + "".join(missing[:8]) + ")")
        return sorted(reasons)

    # ---- styles ----
    def _chain(self, style_id):
        out, seen = [], set()
        while style_id and style_id not in seen and style_id in self.by_id:
            seen.add(style_id)
            out.append(self.by_id[style_id])
            style_id = _attr(self.by_id[style_id].find(W + "basedOn"), "val")
        return list(reversed(out))

    def _default_style(self):
        for s in self.styles.findall(W + "style"):
            if s.get(W + "type") == "paragraph" and s.get(W + "default") == "1":
                return s.get(W + "styleId")
        return "Normal"

    def _rpr_layers(self, p_style, r):
        dd = self.styles.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
        layers = [dd] + [s.find(W + "rPr") for s in self._chain(p_style)]
        rpr = r.find(W + "rPr")
        if rpr is not None and rpr.find(W + "rStyle") is not None:
            layers += [s.find(W + "rPr") for s in self._chain(_attr(rpr.find(W + "rStyle"), "val"))]
        layers.append(rpr)
        return [x for x in layers if x is not None]

    def _ppr_layers(self, p_style, p):
        dd = self.styles.find(f"{W}docDefaults/{W}pPrDefault/{W}pPr")
        return [x for x in [dd] + [s.find(W + "pPr") for s in self._chain(p_style)] + [p.find(W + "pPr")] if x is not None]

    def _font(self, layers):
        name = None
        for layer in layers:
            f = layer.find(W + "rFonts")
            if f is None:
                continue
            if _attr(f, "ascii"):
                name = _attr(f, "ascii")
            elif _attr(f, "asciiTheme"):
                name = self.theme.get("major" if "major" in _attr(f, "asciiTheme") else "minor", "Calibri")
        return name or "Times New Roman"

    @staticmethod
    def _onoff(layers, tag):
        v = False
        for layer in layers:
            e = layer.find(W + tag)
            if e is not None:
                v = _attr(e, "val", "1") not in ("0", "false", "off")
        return v

    def run_props(self, p_style, r):
        layers = self._rpr_layers(p_style, r)
        size, color = 10.0, (0.0, 0.0, 0.0)
        for layer in layers:
            s = layer.find(W + "sz")
            if s is not None:
                size = int(_attr(s, "val")) / 2
            c = layer.find(W + "color")
            if c is not None and _attr(c, "val") not in (None, "auto") and _HEX.match(_attr(c, "val")):
                color = _rgb(_attr(c, "val"))
        return self._font(layers), size, self._onoff(layers, "b"), self._onoff(layers, "i"), color

    def _numpr(self, p):
        ppr = p.find(W + "pPr")
        sid = _attr(ppr.find(W + "pStyle") if ppr is not None else None, "val", self._default_style())
        num = None
        for layer in self._ppr_layers(sid, p):
            if layer.find(W + "numPr") is not None:
                num = layer.find(W + "numPr")
        return num

    def _level(self, numpr):
        if self.numbering is None:
            return None
        nid = _attr(numpr.find(W + "numId"), "val")
        lvl = int(_attr(numpr.find(W + "ilvl"), "val", 0) or 0)
        num = next((n for n in self.numbering.findall(W + "num") if _attr(n, "numId") == nid), None)
        if num is None:
            return None
        aid = _attr(num.find(W + "abstractNumId"), "val")
        absn = next((a for a in self.numbering.findall(W + "abstractNum") if _attr(a, "abstractNumId") == aid), None)
        return next((x for x in absn.findall(W + "lvl") if int(_attr(x, "ilvl", 0)) == lvl), None) if absn is not None else None

    def _is_bullet(self, numpr) -> bool:
        if _attr(numpr.find(W + "numId"), "val") == "0":
            return True  # numbering switched off
        lv = self._level(numpr)
        return (lv is not None and _attr(lv.find(W + "numFmt"), "val") == "bullet"
                and _attr(lv.find(W + "lvlText"), "val", "") in BULLET_TEXT)

    def paras(self) -> list[Para]:
        default = self._default_style()
        out = []
        for p in self.body.iter(W + "p"):
            ppr = p.find(W + "pPr")
            sid = _attr(ppr.find(W + "pStyle") if ppr is not None else None, "val", default)
            para = Para(runs=[], style=sid)
            num = None
            for layer in self._ppr_layers(sid, p):
                sp = layer.find(W + "spacing")
                if sp is not None:
                    if _attr(sp, "before") is not None:
                        para.before = _tw(_attr(sp, "before"))
                    if _attr(sp, "after") is not None:
                        para.after = _tw(_attr(sp, "after"))
                    if _attr(sp, "line") is not None:
                        para.rule = _attr(sp, "lineRule", "auto")
                        para.line = int(_attr(sp, "line")) / 240 if para.rule == "auto" else _tw(_attr(sp, "line"))
                ind = layer.find(W + "ind")
                if ind is not None:
                    if _attr(ind, "left") is not None:
                        para.left = _tw(_attr(ind, "left"))
                    if _attr(ind, "right") is not None:
                        para.right = _tw(_attr(ind, "right"))
                    if _attr(ind, "hanging") is not None:
                        para.first = -_tw(_attr(ind, "hanging"))
                    if _attr(ind, "firstLine") is not None:
                        para.first = _tw(_attr(ind, "firstLine"))
                cs = layer.find(W + "contextualSpacing")
                if cs is not None:
                    para.contextual = _attr(cs, "val", "1") not in ("0", "false", "off")
                if layer.find(W + "numPr") is not None:
                    num = layer.find(W + "numPr")
                tabs = layer.find(W + "tabs")
                if tabs is not None:
                    para.tabs = sorted((_tw(_attr(t, "pos")), _attr(t, "val")) for t in tabs if _attr(t, "val") != "clear")
                bdr = layer.find(W + "pBdr")
                if bdr is not None:
                    for side in ("bottom", "left"):
                        e = bdr.find(W + side)
                        if e is not None and _attr(e, "val") not in ("nil", "none"):
                            c = _attr(e, "color", "000000")
                            v = (int(_attr(e, "sz", 4)) / 8, float(_attr(e, "space", 0)),
                                 (0.0, 0.0, 0.0) if c == "auto" or not _HEX.match(c) else _rgb(c))
                            setattr(para, "bottom" if side == "bottom" else "leftbar", v)
                shd = layer.find(W + "shd")
                if shd is not None and _attr(shd, "fill") not in (None, "auto") and _HEX.match(_attr(shd, "fill")):
                    para.shade = _rgb(_attr(shd, "fill"))
            if num is not None and _attr(num.find(W + "numId"), "val") != "0":
                lv = self._level(num)
                if lv is not None:
                    para.bullet = True
                    ind = lv.find(f"{W}pPr/{W}ind")
                    if ind is not None:
                        para.left = _tw(_attr(ind, "left", 0))
                        if _attr(ind, "hanging"):
                            para.first = -_tw(_attr(ind, "hanging"))
            for r in p.iter(W + "r"):
                font, size, b, i, color = self.run_props(sid, r)
                text = []
                for ch in r:
                    if ch.tag == W + "t":
                        text.append(ch.text or "")
                    elif ch.tag == W + "tab":
                        text.append("\t")
                    elif ch.tag == W + "br":
                        text.append("\n")
                if text:
                    para.runs.append(Run("".join(text), font, size, b, i, color))
            if not para.runs:  # an empty paragraph still takes a line at the paragraph mark's size
                font, size, b, i, color = self.run_props(sid, etree.Element(W + "r"))
                para.runs.append(Run("", font, size, b, i, color))
            out.append(para)
        return out


def _as_parent(layer):
    """A copy of a style's pPr or rPr under a paragraph or run, so _check_tree checks it like one in the text."""
    el = etree.Element(layer.tag)
    for ch in layer:
        el.append(etree.fromstring(etree.tostring(ch)))
    holder = etree.Element(W + "p" if _ln(layer.tag) == "pPr" else W + "r")
    holder.append(el)
    return holder


# ---------- fonts ----------

@lru_cache(maxsize=None)
def _font(family: str, bold: bool, italic: bool) -> Font:
    return Font(FONT_DIR / f"{family}-{STYLE_FILE[(bold, italic)]}.ttf")


def _run_font(run: Run) -> Font:
    return _font(FAMILIES.get(run.font.lower(), "Caladea"), run.bold, run.italic)


# ---------- layout ----------

def layout(d: Doc) -> tuple[float, float, list[list[tuple]]]:
    """Page width and height, then pages of drawing operations: ("text", font, size, colour, x, baseline, string), ("rect", colour, x, y, w, h),
    ("line", colour, width, x1, y1, x2, y2). Points from the top left."""
    pg = d.body.find(f"{W}sectPr/{W}pgSz")
    mar = d.body.find(f"{W}sectPr/{W}pgMar")
    pw, ph = _tw(_attr(pg, "w", 12240)), _tw(_attr(pg, "h", 15840))
    m = {k: _tw(_attr(mar, k, 1440)) for k in ("top", "bottom", "left", "right")}
    pages: list[list[tuple]] = [[]]
    y = m["top"]
    paras = d.paras()
    prev, prev_after = None, 0.0
    limit = ph - m["bottom"] + 0.01

    def measure(run: Run, s: str) -> float:
        return _run_font(run).width(s, run.size)

    def line_box(frags) -> tuple[float, float]:
        h = a = 0.0
        for run, _, _ in frags:
            f = _run_font(run)
            h = max(h, (f.ascent - f.descent + f.line_gap) / f.units * run.size)
            a = max(a, f.ascent / f.units * run.size)
        return h, a

    for idx, para in enumerate(paras):
        x_left = m["left"] + para.left
        x_right = pw - m["right"] - para.right
        lines, cur = [], []
        x = x_left if para.bullet else x_left + para.first
        tokens = [(run, tok) for run in para.runs
                  for tok in re.findall(r"\n|\t|[^\S\n\t]+|[^\s-]+-+(?=[^\s-])|[^\s]+", run.text)] or [(para.runs[0], "")]

        def next_tab(xpos):
            rel = xpos - m["left"]
            for pos, al in para.tabs:
                if pos > rel + 0.01:
                    return m["left"] + pos, al
            return m["left"] + (int(rel // d.default_tab) + 1) * d.default_tab, "left"

        i = 0
        while i < len(tokens):
            run, tok = tokens[i]
            if tok == "\n":
                lines.append(cur)
                cur = []
                x = x_left
                i += 1
                continue
            if tok == "\t":
                tx, al = next_tab(x)
                if al in ("right", "end"):
                    j, seg = i + 1, []
                    while j < len(tokens) and tokens[j][1] not in ("\t", "\n"):
                        seg.append(tokens[j])
                        j += 1
                    xs = tx - sum(measure(r, t) for r, t in seg)
                    for r, t in seg:
                        cur.append((r, t, xs))
                        xs += measure(r, t)
                    x, i = tx, j
                    continue
                if tx > x_right:
                    lines.append(cur)
                    cur = []
                    x = x_left
                else:
                    x = tx
                i += 1
                continue
            wd = measure(run, tok)
            if tok.strip() and x + wd > x_right + 0.01 and cur:
                while cur and not cur[-1][1].strip():
                    cur.pop()
                lines.append(cur)
                cur = []
                x = x_left
            if not tok.strip() and not cur and lines:
                i += 1
                continue  # no leading space on a wrapped line
            cur.append((run, tok, x))
            x += wd
            i += 1
        lines.append(cur)

        # spacing: contextual spacing between list items; between paragraphs the larger of after and before
        before, after = para.before, para.after
        if prev is not None and para.contextual and prev.style == para.style:
            before = 0.0
        if idx + 1 < len(paras) and para.contextual and paras[idx + 1].style == para.style:
            after = 0.0
        y += max(0.0, before - prev_after) if prev is not None and before > 0 else before

        heights = []
        for li, ln in enumerate(lines):
            h, a = line_box(ln or [(para.runs[0], "", 0)])
            if li == 0 and para.bullet:
                s = para.runs[0].size
                h, a = max(h, (BULLET_ASC + BULLET_DESC) * s), max(a, BULLET_ASC * s)
            lh = h * para.line if para.rule == "auto" else para.line if para.rule == "exact" else max(h, para.line)
            # LibreOffice lays out in whole twips; a line fits when its text does (the 1.15 extra may hang over)
            heights.append((math.floor(lh * 20) / 20, a, math.floor(h * 20) / 20))
        fit, yy = 0, y
        for lh, _, hh in heights:
            if yy + hh > limit:
                break
            yy += lh
            fit += 1
        n, breaks = len(lines), set()
        if fit < n and y > m["top"] + 0.01:  # two-line widow and orphan control
            if fit < 2 or n - fit < 2 or n <= 3:
                k = fit if n - fit >= 2 else n - 2
                breaks.add(0 if k < 2 else k)
            else:
                breaks.add(fit)
        for li, (ln, (lh, asc, h)) in enumerate(zip(lines, heights)):
            if li in breaks or (li > 0 and y + h > limit):
                pages.append([])
                y = m["top"]
            ops = pages[-1]
            bar = (para.leftbar[1] + para.leftbar[0]) if para.leftbar else 0.0
            band = h if li == n - 1 else lh  # LibreOffice: the last line's extra 1.15 spacing falls below the band
            if para.shade:
                ops.append(("rect", para.shade, m["left"] + para.left - bar, y, x_right - (m["left"] + para.left) + bar, band))
            if para.leftbar:
                wbar, space, col = para.leftbar
                ops.append(("rect", col, m["left"] + para.left - space - wbar, y, wbar, band))
            base = y + asc
            if li == 0 and para.bullet:
                s = para.runs[0].size
                ops.append(("text", _font("Caladea", False, False), s * BULLET_SCALE, (0.0, 0.0, 0.0),
                            x_left + para.first + BULLET_DX * s, base + BULLET_DY * s, "•"))
            seg = None  # join the words of one run into one string, real spaces and all (what an ATS reads)
            for run, tok, fx in ln:
                f = _run_font(run)
                if seg and seg[0] is run and abs(seg[2] - fx) < 0.01:
                    seg[3] += tok
                    seg[2] = fx + f.width(tok, run.size)
                    continue
                if seg and seg[3].strip():
                    ops.append(("text", _run_font(seg[0]), seg[0].size, seg[0].color, seg[1], base, seg[3]))
                seg = [run, fx, fx + f.width(tok, run.size), tok]
            if seg and seg[3].strip():
                ops.append(("text", _run_font(seg[0]), seg[0].size, seg[0].color, seg[1], base, seg[3]))
            y += lh
        if para.bottom:  # drawn under the text itself; the last line's extra spacing goes below the rule
            wb, space, col = para.bottom
            ry = y - (heights[-1][0] - heights[-1][2]) + space
            pages[-1].append(("line", col, wb, m["left"] + para.left, ry + wb / 2, x_right, ry + wb / 2))
            y += space + wb
        y += after
        prev_after, prev = after, para
    return pw, ph, pages


# ---------- the PDF file ----------

def _n(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def write_pdf(pw: float, ph: float, pages: list[list[tuple]], dst: Path, title: str = "") -> None:
    fonts: dict[Path, dict] = {}  # font file -> {"font", "name", "used": {gid: char}}
    streams = []
    for ops in pages:
        out = []
        for op in ops:
            if op[0] == "rect":
                _, (r, g, b), x, y, w, h = op
                out.append(f"{_n(r)} {_n(g)} {_n(b)} rg {_n(x)} {_n(ph - y - h)} {_n(w)} {_n(h)} re f")
            elif op[0] == "line":
                _, (r, g, b), wd, x1, y1, x2, y2 = op
                out.append(f"{_n(r)} {_n(g)} {_n(b)} RG {_n(wd)} w {_n(x1)} {_n(ph - y1)} m {_n(x2)} {_n(ph - y2)} l S")
            else:
                _, font, size, (r, g, b), x, base, text = op
                entry = fonts.setdefault(font.path, {"font": font, "res": f"F{len(fonts) + 1}", "used": {}})
                gids = []
                for ch in text:
                    gid = font.gid(ch)
                    entry["used"].setdefault(gid, ch)
                    gids.append(f"{gid:04X}")
                out.append(f"BT /{entry['res']} {_n(size)} Tf {_n(r)} {_n(g)} {_n(b)} rg 1 0 0 1 {_n(x)} {_n(ph - base)} Tm "
                           f"<{''.join(gids)}> Tj ET")
        streams.append("\n".join(out).encode("latin-1"))

    objs: list[bytes] = []

    def add(body: bytes | str) -> int:
        objs.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objs)

    def stream(data: bytes, extra: str = "") -> int:
        z = zlib.compress(data, 9)
        return add(f"<< /Length {len(z)} /Filter /FlateDecode{extra} >>\nstream\n".encode("latin-1") + z + b"\nendstream")

    font_refs = {}
    for entry in fonts.values():
        f: Font = entry["font"]
        used = entry["used"]
        tag = "".join(chr(65 + b % 26) for b in hashlib.sha1(repr(sorted(used)).encode()).digest()[:6])
        name = f"{tag}+{f.path.stem.replace('-Regular', '')}"
        sub = f.subset(set(used))
        ff = stream(sub, f" /Length1 {len(sub)}")
        k = 1000 / f.units
        flags = 2 | 32 | (64 if f.italic_angle else 0)
        desc = add(f"<< /Type /FontDescriptor /FontName /{name} /Flags {flags} /FontBBox [{' '.join(_n(v * k) for v in f.bbox)}] "
                   f"/ItalicAngle {_n(f.italic_angle)} /Ascent {_n(f.ascent * k)} /Descent {_n(f.descent * k)} "
                   f"/CapHeight {_n(f.cap_height * k)} /StemV {120 if f.bold else 80} /FontFile2 {ff} 0 R >>")
        widths = " ".join(f"{g} [{_n(f.advances[g] * k)}]" for g in sorted(used))
        cid = add(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} /CIDSystemInfo << /Registry (Adobe) "
                  f"/Ordering (Identity) /Supplement 0 >> /FontDescriptor {desc} 0 R /W [{widths}] /CIDToGIDMap /Identity >>")
        pairs = sorted(used.items())
        cmap = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
                "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
                "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
                "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
        for i in range(0, len(pairs), 100):
            chunk = pairs[i: i + 100]
            cmap.append(f"{len(chunk)} beginbfchar")
            cmap += [f"<{g:04X}> <{ch.encode('utf-16-be').hex().upper()}>" for g, ch in chunk]
            cmap.append("endbfchar")
        cmap += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
        tu = stream("\n".join(cmap).encode("latin-1"))
        font_refs[entry["res"]] = add(f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H "
                                      f"/DescendantFonts [{cid} 0 R] /ToUnicode {tu} 0 R >>")
    res = "<< /Font << " + " ".join(f"/{k} {v} 0 R" for k, v in font_refs.items()) + " >> >>"
    pages_id = len(objs) + 1 + 2 * len(streams)  # the Pages object comes after every page and its contents
    kids = []
    for s in streams:
        c = stream(s)
        kids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {_n(pw)} {_n(ph)}] /Resources {res} "
                        f"/Contents {c} 0 R >>"))
    assert add(f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>") == pages_id
    esc = title.encode("utf-16-be").hex().upper()
    info = add("<< /Producer (jobsearchPal)" + (f" /Title <FEFF{esc}>" if title else "") + " >>")
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    tmp = dst.with_name(dst.name + ".part")
    tmp.write_bytes(bytes(out))
    tmp.replace(dst)


# ---------- entry points ----------

def check(path: Path) -> list[str]:
    """What in this .docx the Python PDF maker can't draw, in plain words. Empty: it can make this PDF."""
    try:
        return Doc(Path(path)).check()
    except (KeyError, zipfile.BadZipFile, etree.XMLSyntaxError) as e:
        return [f"a file it can't read ({e.__class__.__name__})"]


def convert(path: Path, outdir: Path | None = None) -> Path:
    """The PDF next to the .docx (or in outdir). Raises Unsupported when check() finds anything."""
    path = Path(path)
    d = Doc(path)
    reasons = d.check()
    if reasons:
        raise Unsupported(reasons)
    pw, ph, pages = layout(d)
    dst = (Path(outdir) if outdir else path.parent) / (path.stem + ".pdf")
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_pdf(pw, ph, pages, dst, title=path.stem)
    return dst

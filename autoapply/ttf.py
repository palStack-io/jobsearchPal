"""Just enough TrueType for the PDF maker: metrics, character widths, and a subset to embed.

Reads the tables a layout and a PDF need (head, hhea, OS/2, hmtx, cmap, loca, glyf, post). The subset keeps every glyph
id where it was and empties the glyphs that are not used, so a PDF can address glyphs by id (Identity-H) with no
remapping. No dependencies beyond the standard library.
"""
from __future__ import annotations

import struct
from functools import cached_property
from pathlib import Path


def _checksum(data: bytes) -> int:
    data += b"\0" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF


class Font:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        n = struct.unpack(">H", self.data[4:6])[0]
        self.tables: dict[str, tuple[int, int]] = {}
        for i in range(n):
            tag, _, off, ln = struct.unpack(">4sIII", self.data[12 + 16 * i: 28 + 16 * i])
            self.tables[tag.decode("latin-1")] = (off, ln)
        if "glyf" not in self.tables:
            raise ValueError(f"{self.path.name}: not a TrueType-outline font")
        head = self.table("head")
        self.units = struct.unpack(">H", head[18:20])[0]
        self.bbox = struct.unpack(">4h", head[36:44])
        self.long_loca = struct.unpack(">h", head[50:52])[0] == 1
        hhea = self.table("hhea")
        self.ascent, self.descent, self.line_gap = struct.unpack(">hhh", hhea[4:10])
        self.n_hmetrics = struct.unpack(">H", hhea[34:36])[0]
        self.n_glyphs = struct.unpack(">H", self.table("maxp")[4:6])[0]
        os2 = self.table("OS/2")
        self.win_ascent, self.win_descent = struct.unpack(">HH", os2[74:78])
        self.cap_height = struct.unpack(">h", os2[88:90])[0] if len(os2) >= 90 else self.ascent
        post = self.table("post") if "post" in self.tables else b"\0" * 8
        self.italic_angle = struct.unpack(">i", post[4:8])[0] / 65536.0
        self.bold = bool(struct.unpack(">H", os2[62:64])[0] & 0x20)  # fsSelection bit 5

    def table(self, tag: str) -> bytes:
        off, ln = self.tables[tag]
        return self.data[off: off + ln]

    # ---- characters ----
    @cached_property
    def cmap(self) -> dict[int, int]:
        """Unicode code point -> glyph id, from the best Unicode subtable (format 12, else format 4)."""
        c = self.table("cmap")
        n = struct.unpack(">H", c[2:4])[0]
        subs = {}
        for i in range(n):
            pid, eid, off = struct.unpack(">HHI", c[4 + 8 * i: 12 + 8 * i])
            subs[(pid, eid)] = off
        out: dict[int, int] = {}
        for key in ((3, 10), (0, 4), (3, 1), (0, 3)):
            if key not in subs:
                continue
            off = subs[key]
            fmt = struct.unpack(">H", c[off: off + 2])[0]
            if fmt == 12:
                ngroups = struct.unpack(">I", c[off + 12: off + 16])[0]
                for g in range(ngroups):
                    start, end, gid = struct.unpack(">III", c[off + 16 + 12 * g: off + 28 + 12 * g])
                    for cp in range(start, end + 1):
                        out[cp] = gid + cp - start
                return out
            if fmt == 4:
                segx2 = struct.unpack(">H", c[off + 6: off + 8])[0]
                seg = segx2 // 2
                ends = struct.unpack(f">{seg}H", c[off + 14: off + 14 + segx2])
                starts = struct.unpack(f">{seg}H", c[off + 16 + segx2: off + 16 + 2 * segx2])
                deltas = struct.unpack(f">{seg}h", c[off + 16 + 2 * segx2: off + 16 + 3 * segx2])
                ro_at = off + 16 + 3 * segx2
                ros = struct.unpack(f">{seg}H", c[ro_at: ro_at + segx2])
                for s in range(seg):
                    for cp in range(starts[s], ends[s] + 1):
                        if cp == 0xFFFF:
                            continue
                        if ros[s] == 0:
                            gid = (cp + deltas[s]) & 0xFFFF
                        else:
                            at = ro_at + 2 * s + ros[s] + 2 * (cp - starts[s])
                            gid = struct.unpack(">H", c[at: at + 2])[0]
                            gid = (gid + deltas[s]) & 0xFFFF if gid else 0
                        if gid:
                            out[cp] = gid
                return out
        raise ValueError(f"{self.path.name}: no Unicode cmap")

    @cached_property
    def advances(self) -> list[int]:
        h = self.table("hmtx")
        adv = list(struct.unpack(f">{self.n_hmetrics * 2}H", h[: 4 * self.n_hmetrics])[0::2])
        return adv + [adv[-1]] * (self.n_glyphs - self.n_hmetrics)

    def has(self, ch: str) -> bool:
        return ord(ch) in self.cmap

    def gid(self, ch: str) -> int:
        return self.cmap.get(ord(ch), 0)

    def width(self, text: str, size: float) -> float:
        """Width in points at this size: the sum of advances, no kerning (what LibreOffice's layout matched)."""
        adv, cmap = self.advances, self.cmap
        return sum(adv[cmap.get(ord(ch), 0)] for ch in text) * size / self.units

    def glyph_bbox(self, ch: str) -> tuple[int, int, int, int] | None:
        start, end = self._loca[self.gid(ch)], self._loca[self.gid(ch) + 1]
        if end <= start:
            return None
        g = self.table("glyf")[start: end]
        return struct.unpack(">4h", g[2:10])

    # ---- subset ----
    @cached_property
    def _loca(self) -> list[int]:
        loca = self.table("loca")
        if self.long_loca:
            return list(struct.unpack(f">{self.n_glyphs + 1}I", loca[: 4 * (self.n_glyphs + 1)]))
        return [x * 2 for x in struct.unpack(f">{self.n_glyphs + 1}H", loca[: 2 * (self.n_glyphs + 1)])]

    def _components(self, glyf: bytes, gid: int) -> list[int]:
        start, end = self._loca[gid], self._loca[gid + 1]
        if end - start < 10 or struct.unpack(">h", glyf[start: start + 2])[0] >= 0:
            return []
        out, at = [], start + 10
        while True:
            flags, comp = struct.unpack(">HH", glyf[at: at + 4])
            out.append(comp)
            at += 4 + (4 if flags & 0x0001 else 2)
            at += 8 if flags & 0x0080 else 4 if flags & 0x0040 else 2 if flags & 0x0008 else 0
            if not flags & 0x0020:
                return out

    def subset(self, gids: set[int]) -> bytes:
        """A font holding only these glyphs (plus .notdef and composite parts), glyph ids unchanged."""
        glyf = self.table("glyf")
        keep, todo = {0}, set(gids) | {0}
        while todo:
            g = todo.pop()
            if g in keep and g != 0:
                continue
            keep.add(g)
            todo |= set(self._components(glyf, g)) - keep
        new_glyf, offsets = bytearray(), []
        for g in range(self.n_glyphs):
            offsets.append(len(new_glyf))
            if g in keep:
                new_glyf += glyf[self._loca[g]: self._loca[g + 1]]
                new_glyf += b"\0" * (-len(new_glyf) % 4)
        offsets.append(len(new_glyf))
        loca = struct.pack(f">{len(offsets)}I", *offsets)
        head = bytearray(self.table("head"))
        head[8:12] = b"\0\0\0\0"  # checkSumAdjustment, set below
        head[50:52] = struct.pack(">h", 1)  # long loca
        tables = {"head": bytes(head), "hhea": self.table("hhea"), "maxp": self.table("maxp"), "hmtx": self.table("hmtx"),
                  "loca": loca, "glyf": bytes(new_glyf), "OS/2": self.table("OS/2")}
        for tag in ("cvt ", "fpgm", "prep"):  # hinting programs the glyphs may call
            if tag in self.tables:
                tables[tag] = self.table(tag)
        return _assemble(tables)


def _assemble(tables: dict[str, bytes]) -> bytes:
    tags = sorted(tables)
    n = len(tags)
    es = max(i for i in range(16) if 2 ** i <= n)
    header = struct.pack(">IHHHH", 0x00010000, n, 16 * 2 ** es, es, 16 * n - 16 * 2 ** es)
    off = 12 + 16 * n
    directory, body = b"", b""
    for t in tags:
        data = tables[t]
        directory += struct.pack(">4sIII", t.encode("latin-1"), _checksum(data), off + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    font = bytearray(header + directory + body)
    pos = 12 + 16 * tags.index("head")
    head_off = struct.unpack(">I", font[pos + 8: pos + 12])[0]
    adj = (0xB1B0AFBA - _checksum(bytes(font))) & 0xFFFFFFFF
    font[head_off + 8: head_off + 12] = struct.pack(">I", adj)
    return bytes(font)

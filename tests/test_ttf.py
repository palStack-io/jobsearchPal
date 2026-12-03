"""The TrueType reader and subsetter behind the PDF maker, on the bundled Caladea."""
import hashlib
import struct
from pathlib import Path

from autoapply.ttf import Font

FONTS = Path(__file__).parent.parent / "autoapply" / "fonts"


def test_bundled_caladea_is_the_cambria_twin():
    """The Chrome OS Caladea 1.002 (what LibreOffice ships), not the redrawn Google Fonts one: other widths."""
    got = hashlib.sha256((FONTS / "Caladea-Regular.ttf").read_bytes()).hexdigest()
    assert got.startswith("d2f6cad33f191e65")
    f = Font(FONTS / "Caladea-Regular.ttf")
    assert (f.ascent, f.descent) == (950, -222)


def test_subset_keeps_glyph_ids_and_is_a_valid_font(tmp_path):
    f = Font(FONTS / "Caladea-Bold.ttf")
    used = {f.gid(c) for c in "Résumé 10+"}
    sub = f.subset(used)
    assert len(sub) < len(f.data) / 3
    p = tmp_path / "sub.ttf"
    p.write_bytes(sub)
    s = Font(p)
    assert s.n_glyphs == f.n_glyphs and s.advances == f.advances
    size = lambda font, g: font._loca[g + 1] - font._loca[g]  # noqa: E731
    assert all(size(s, g) == size(f, g) for g in used)
    assert size(s, f.gid("Z")) == 0 and size(f, f.gid("Z")) > 0
    total = sum(struct.unpack(f">{len(sub) // 4}I", sub + b"\0" * (-len(sub) % 4)))
    assert total & 0xFFFFFFFF == 0xB1B0AFBA  # the whole-font checksum every font file must have

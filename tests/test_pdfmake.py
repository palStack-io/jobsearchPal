"""The Python PDF maker: same pages and lines as LibreOffice on the app's own files, and a refusal (never a guess) for
anything else. LibreOffice's lines for the fixture files are stored (tests/fixtures/pdfmake), so CI needs no LibreOffice."""
import datetime as dt
import json
import re
from pathlib import Path

import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import parse_xml
from pypdf import PdfReader

from autoapply import docs, pdfmake, resume_rebuild

FX = Path(__file__).parent / "fixtures" / "pdfmake"
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def _lines(pdf: Path) -> list[list[str]]:
    """Per page, the lines pypdf reads (what an ATS sees), bullets removed, spaces collapsed."""
    return [[re.sub(r"\s+", " ", ln.replace("", "").replace("•", "")).strip()
             for ln in pg.extract_text().split("\n") if ln.strip()] for pg in PdfReader(pdf).pages]


# ---------- matches LibreOffice ----------

LO = json.loads((FX / "libreoffice-lines.json").read_text())["pages"]


@pytest.mark.parametrize("name", sorted(LO))
def test_same_pages_and_lines_as_libreoffice(tmp_path, name):
    pdf = pdfmake.convert(FX / f"{name}.docx", tmp_path)
    assert _lines(pdf) == LO[name]


def test_text_has_real_spaces_and_a_real_bullet(tmp_path):
    pdf = pdfmake.convert(FX / "a-short-navy-resume.docx", tmp_path)
    raw = PdfReader(pdf).pages[0].extract_text()
    assert "Cut month-end close from 9 days to 4 by" in raw  # one string per run with spaces, not placed words
    assert "•" in raw  # LibreOffice's Symbol bullet reads as junk (U+F0B7); ours is a bullet


def test_fonts_are_embedded_subsets(tmp_path):
    pdf = pdfmake.convert(FX / "b-medium-teal-resume.docx", tmp_path)
    fonts = set()
    for page in PdfReader(pdf).pages:
        for f in page["/Resources"]["/Font"].values():
            f = f.get_object()
            desc = f["/DescendantFonts"][0].get_object()["/FontDescriptor"].get_object()
            assert "/FontFile2" in desc and "/ToUnicode" in f
            fonts.add(str(f["/BaseFont"]).split("+")[1])
    assert fonts == {"Caladea", "Caladea-Bold"}
    assert pdf.stat().st_size < 40_000


# ---------- everything the app builds is inside the allowlist ----------

def _resume_data(name="Jo Rivera"):
    bullets = ["Cut month-end close from **9 days to 4** by rebuilding the workbook.", "Led a team of **12** on time."]
    return {"name": name, "contact": "Boston, MA | jo@example.com | 617-555-0100", "headline": "ANALYST · FP&A",
            "summary": "Analyst with **10+ years** in FP&A.", "skills": [{"label": "Tools", "text": "Excel, SQL"}],
            "experience": [{"title": "Analyst", "org": "Example Co", "dates": "2020 – 2024", "bullets": bullets}],
            "education": ["B.S. Finance (2009)"], "other": [{"heading": "Certifications", "lines": ["CMA (2015)"]}]}


@pytest.mark.parametrize("look", list(docs.LOOKS))
def test_every_look_and_cover_letter_is_drawn_in_python(tmp_path, look):
    base = tmp_path / "base.docx"
    resume_rebuild.build(_resume_data("José Muñoz-Ñúñez"), base)
    cover = {"to": "Hiring Team", "greeting": "Dear Hiring Team,", "paragraphs": ["One.", "Two."], "sign_off": "Sincerely,"}
    out = docs.build(base, {"company": "Acme", "cover_letter": cover, "resume": {}}, tmp_path / "o", last_name="Rivera",
                     pdf=False, today=dt.date(2026, 12, 2), look=look)
    for kind in ("resume", "cover_letter"):
        assert pdfmake.check(Path(out[kind])) == [], (look, kind)
    for i, step in enumerate(docs.FIT_STEPS):  # the page-fit steps change margins, spacing and sizes only
        d = docx.Document(out["resume"])
        docs._tighten(d, *step)
        d.save(tmp_path / f"fit{i}.docx")
        assert pdfmake.check(tmp_path / f"fit{i}.docx") == []


# ---------- anything else is refused, never guessed ----------

def _doc(tmp_path, name, build):
    d = docx.Document()
    d.styles["Normal"].font.name = "Cambria"
    build(d)
    p = tmp_path / f"{name}.docx"
    d.save(p)
    return p


def _append(d, text, xml):
    p = d.add_paragraph(text)
    p._p.append(parse_xml(xml))


SILENT = {  # each one came out different from LibreOffice in the spike, and nothing flagged it
    "a field": lambda d: _append(d, "Page ", f'<w:fldSimple {NS} w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple>'),
    "a field ": lambda d: [_append(d, "", f'<w:r {NS}><w:fldChar w:fldCharType="begin"/></w:r>'),
                           d.paragraphs[-1]._p.append(parse_xml(f'<w:r {NS}><w:instrText> DATE </w:instrText></w:r>'))],
    "all caps": lambda d: setattr(d.add_paragraph().add_run("word").font, "all_caps", True),
    "a non-breaking hyphen": lambda d: _append(d, "", f'<w:r {NS}><w:t>a</w:t><w:noBreakHyphen/><w:t>b</w:t></w:r>'),
    "a soft hyphen": lambda d: _append(d, "", f'<w:r {NS}><w:t>a</w:t><w:softHyphen/><w:t>b</w:t></w:r>'),
    "a page break": lambda d: d.add_paragraph().add_run().add_break(WD_BREAK.PAGE),
    "more than one section": lambda d: [d.add_paragraph("one"), d.add_section(), d.add_paragraph("two")],
    "tracked changes": lambda d: _append(d, "", f'<w:del {NS} w:id="1" w:author="a"><w:r><w:delText>x</w:delText></w:r></w:del>'),
    "a symbol": lambda d: _append(d, "", f'<w:r {NS}><w:sym w:font="Wingdings" w:char="F0A7"/></w:r>'),
    "a link": lambda d: _append(d, "", f'<w:hyperlink {NS}><w:r><w:t>x</w:t></w:r></w:hyperlink>'),
    "a smart tag": lambda d: _append(d, "", f'<w:smartTag {NS} w:uri="u" w:element="e"><w:r><w:t>x</w:t></w:r></w:smartTag>'),
    "a table": lambda d: d.add_table(rows=1, cols=2),
    "a header": lambda d: setattr(d.sections[0].header.paragraphs[0], "text", "Jo Rivera"),
    "a numbered list": lambda d: d.add_paragraph("one", style="List Number"),
    "the font Garamond": lambda d: setattr(d.add_paragraph().add_run("x").font, "name", "Garamond"),
    "centred text": lambda d: setattr(d.add_paragraph("x"), "alignment", WD_ALIGN_PARAGRAPH.CENTER),
    "underlining": lambda d: setattr(d.add_paragraph().add_run("x").font, "underline", True),
    "characters the bundled font lacks": lambda d: d.add_paragraph("履歴書"),
}


@pytest.mark.parametrize("what", sorted(SILENT))
def test_refused(tmp_path, what):
    path = _doc(tmp_path, "case", SILENT[what])
    reasons = pdfmake.check(path)
    assert reasons, what
    with pytest.raises(pdfmake.Unsupported):
        pdfmake.convert(path, tmp_path)
    assert not (tmp_path / "case.pdf").exists()


def test_reasons_are_plain_words(tmp_path):
    path = _doc(tmp_path, "t", lambda d: [d.add_table(rows=1, cols=1), setattr(d.add_paragraph().add_run("x").font, "name", "Garamond")])
    assert pdfmake.check(path) == ["a table", "the font Garamond"]


def test_entities_in_a_docx_are_never_read(tmp_path):
    """A crafted upload must not pull a local file into the PDF (XXE)."""
    import zipfile
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    src = FX / "a-short-navy-resume.docx"
    bad = tmp_path / "bad.docx"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                head, _, rest = data.decode().partition("?>")
                data = (head + f'?><!DOCTYPE d [<!ENTITY x SYSTEM "file://{secret}">]>' + rest).replace(
                    "Jo Rivera", "&x;", 1).encode()
            zout.writestr(item, data)
    reasons = pdfmake.check(bad)
    assert reasons and "TOPSECRET" not in " ".join(reasons)
    with pytest.raises(Exception):
        pdfmake.convert(bad, tmp_path)
    assert not (tmp_path / "bad.pdf").exists()


def test_not_a_docx(tmp_path):
    p = tmp_path / "x.docx"
    p.write_bytes(b"not a zip")
    assert pdfmake.check(p)


# ---------- the engine switch in docs.to_pdf ----------

@pytest.fixture
def lo_calls(monkeypatch):
    calls = []

    def fake(path, outdir=None, soffice=None):
        calls.append(Path(path).name)
        pdf = Path(path).with_suffix(".pdf")
        pdf.write_bytes(b"%PDF-1.4 from LibreOffice")
        return pdf
    monkeypatch.setattr("autoapply.office.convert", fake)
    return calls


def test_auto_uses_python_for_app_files(tmp_path, lo_calls, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_PDF_ENGINE", raising=False)
    src = tmp_path / "r.docx"
    src.write_bytes((FX / "a-short-navy-resume.docx").read_bytes())
    made = docs.to_pdf(src)
    assert made and made.read_bytes().startswith(b"%PDF-1.7") and lo_calls == []


def test_auto_hands_the_rest_to_libreoffice_and_says_why(tmp_path, lo_calls, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_PDF_ENGINE", raising=False)
    src = _doc(tmp_path, "own", lambda d: d.add_table(rows=1, cols=1))
    why = []
    assert docs.to_pdf(src, why) is not None and lo_calls == ["own.docx"] and why == ["a table"]


def test_python_only_never_calls_libreoffice(tmp_path, lo_calls, monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_PDF_ENGINE", "python")
    src = _doc(tmp_path, "own", lambda d: d.add_table(rows=1, cols=1))
    why = []
    assert docs.to_pdf(src, why) is None and lo_calls == [] and why == ["a table"]


def test_libreoffice_engine_keeps_todays_path(tmp_path, lo_calls, monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_PDF_ENGINE", "LibreOffice")
    src = tmp_path / "r.docx"
    src.write_bytes((FX / "a-short-navy-resume.docx").read_bytes())
    docs.to_pdf(src)
    assert lo_calls == ["r.docx"]


def test_unknown_engine_is_auto(monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_PDF_ENGINE", "word")
    assert docs.pdf_engine() == "auto"


def test_a_bug_in_the_maker_falls_back_to_libreoffice(tmp_path, lo_calls, monkeypatch):
    monkeypatch.delenv("AUTOAPPLY_PDF_ENGINE", raising=False)
    monkeypatch.setattr(pdfmake, "convert", lambda *a, **k: 1 / 0)
    src = tmp_path / "r.docx"
    src.write_bytes((FX / "a-short-navy-resume.docx").read_bytes())
    why = []
    assert docs.to_pdf(src, why) is not None and lo_calls == ["r.docx"] and "ZeroDivisionError" in why[0]


def test_build_names_the_reason_when_no_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOAPPLY_PDF_ENGINE", "python")
    base = tmp_path / "base.docx"
    resume_rebuild.build(_resume_data(), base)
    d = docx.Document(base)
    d.add_table(rows=1, cols=1)
    d.save(base)
    out = docs.build(base, {"company": "Acme", "resume": {}}, tmp_path / "o", last_name="Rivera", look="classic")
    assert any("it uses a table, which needs LibreOffice" in p for p in out["problems"])

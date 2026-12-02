"""Spike (d): ten sample resumes for the LibreOffice page-count comparison (throwaway; see README.md).

Varied fonts (ones LibreOffice ships metric twins for, ones it doesn't), lengths just under and just over a page
boundary, a table, two columns, a header, bullets. Run: python make_resumes.py OUT_DIR
"""
import sys
from pathlib import Path

import docx
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt

BULLET = ("Cut month-end close from 9 days to 4 by rebuilding the reconciliation workbook and training 6 analysts "
          "on the new checks, which the controller later rolled out to two more teams")

# (name, font, size, roles, bullets per role, extras)
CASES = [
    ("01-calibri-1p", "Calibri", 11, 3, 4, {}),
    ("02-calibri-edge", "Calibri", 11, 5, 6, {}),          # near the 2-page boundary
    ("03-arial-2p", "Arial", 10.5, 6, 6, {}),
    ("04-times-1p", "Times New Roman", 12, 3, 4, {}),
    ("05-cambria-edge", "Cambria", 11, 5, 6, {}),
    ("06-georgia", "Georgia", 10.5, 4, 5, {}),              # no LibreOffice twin: system font on each OS
    ("07-garamond", "Garamond", 11, 4, 5, {}),              # often missing: substitution
    ("08-helvetica-table", "Helvetica", 10, 4, 4, {"table": True}),
    ("09-calibri-columns", "Calibri", 10, 4, 5, {"columns": 2}),
    ("10-segoe-header", "Segoe UI", 10, 5, 5, {"header": "Jo Rivera | jo@example.com | 617-555-0100"}),
]


def make(out: Path, name, font, size, roles, bullets, extra):
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = font, Pt(size)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    if extra.get("header"):
        d.sections[0].header.paragraphs[0].text = extra["header"]
    d.add_paragraph().add_run("JO RIVERA").bold = True
    d.add_paragraph("Boston, MA | jo@example.com | 617-555-0100 | linkedin.com/in/example")
    d.add_paragraph("Senior Financial Analyst with 10+ years in FP&A, close and reporting for SaaS and healthcare.")
    if extra.get("table"):
        t = d.add_table(rows=3, cols=2)
        for i, c in enumerate(("Excel, SQL, Python", "NetSuite, Adaptive", "Looker, Tableau", "Budgeting",
                               "Forecasting", "Audit support")):
            t.cell(i // 2, i % 2).text = c
    if extra.get("columns"):
        cols = d.sections[0]._sectPr.find(qn("w:cols"))
        if cols is None:
            cols = parse_xml(f"<w:cols {nsdecls('w')}/>")
            d.sections[0]._sectPr.append(cols)
        cols.set(qn("w:num"), str(extra["columns"]))
    d.add_paragraph().add_run("EXPERIENCE").bold = True
    for r in range(roles):
        p = d.add_paragraph()
        p.add_run(f"Finance Manager {r + 1} | Example Co {r + 1}").bold = True
        p.add_run(f"\tJan {2010 + r * 3} - Dec {2012 + r * 3}")
        for b in range(bullets):
            d.add_paragraph(f"{BULLET} ({r}.{b}).", style="List Bullet")
    d.add_paragraph().add_run("EDUCATION").bold = True
    d.add_paragraph("BA Economics | State University\t2009")
    path = out / f"{name}.docx"
    d.save(path)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for c in CASES:
        print(make(out, *c))

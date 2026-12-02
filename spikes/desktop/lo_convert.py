"""Spike (d): convert every .docx in a folder with a given soffice and print page counts as JSON (throwaway).

Run: python lo_convert.py SOFFICE DOCX_DIR OUT_JSON
A fresh LibreOffice profile in a folder whose name has a space and a non-ASCII letter, as the app's data folder may.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from pypdf import PdfReader

soffice, src, out_json = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
profile = Path(tempfile.mkdtemp(prefix="lo profile ä "))
result = {"soffice": soffice, "files": {}}
t0 = time.time()
for f in sorted(src.glob("*.docx")):
    t = time.time()
    p = subprocess.run([soffice, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--convert-to", "pdf",
                        "--outdir", str(src), str(f)], capture_output=True, text=True, timeout=300)
    pdf = f.with_suffix(".pdf")
    result["files"][f.name] = {"pages": len(PdfReader(pdf).pages) if pdf.exists() else None,
                               "seconds": round(time.time() - t, 1), "rc": p.returncode,
                               "err": (p.stderr or "")[-300:]}
    if pdf.exists():
        fonts = set()
        for page in PdfReader(pdf).pages:
            for fo in (page.get("/Resources", {}).get("/Font", {}) or {}).values():
                fonts.add(str(fo.get_object().get("/BaseFont", "")).split("+")[-1])
        result["files"][f.name]["fonts"] = sorted(fonts)
result["total_seconds"] = round(time.time() - t0, 1)
out_json.write_text(json.dumps(result, indent=1))
print(json.dumps({k: (v["pages"], v["seconds"], v.get("fonts")) for k, v in result["files"].items()}, indent=1))
print("total", result["total_seconds"])

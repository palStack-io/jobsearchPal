"""Spike (d): the fontconfig file headless LibreOffice needs on a Mac to see the system's fonts (throwaway).
Without it, Georgia and Helvetica come out as Linux Libertine. Run: python fonts_conf.py LO_FONTS_DIR OUT_FILE"""
import sys
fonts, out = sys.argv[1], sys.argv[2]
open(out, "w").write(f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
 <dir>{fonts}</dir><dir>/System/Library/Fonts</dir><dir>/System/Library/Fonts/Supplemental</dir><dir>/Library/Fonts</dir>
 <dir>~/Library/Fonts</dir><cachedir>~/Library/Caches/jsp-fontconfig</cachedir>
 <alias><family>Garamond</family><prefer><family>EB Garamond</family><family>Liberation Serif</family></prefer></alias>
 <alias><family>Segoe UI</family><prefer><family>Open Sans</family><family>Liberation Sans</family></prefer></alias>
 <alias><family>serif</family><prefer><family>Liberation Serif</family></prefer></alias>
 <alias><family>sans-serif</family><prefer><family>Liberation Sans</family></prefer></alias>
</fontconfig>
""")

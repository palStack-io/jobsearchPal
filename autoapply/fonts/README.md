# Fonts for the PDF maker (autoapply/pdfmake.py)

Caladea 1.002 (Regular, Bold, Italic, BoldItalic) by Huerta Tipográfica for Google: the Chrome OS "crosextrafonts"
release of 2013-02-14, under the Apache License 2.0 (LICENSE-Apache-2.0.txt). It has the same character widths as
Cambria, Word's default body font, and LibreOffice ships these exact files.

Source: https://commondatastorage.googleapis.com/chromeos-localmirror/distfiles/crosextrafonts-20130214.tar.gz

SHA-256:
    74eda4fc5ffba0d8dc4aa76d41499f5ab76168d9ed6141c6417064c6244db9b6  Caladea-Bold.ttf
    f47a35ad6cd0efa9914d93f9d03c93e30c55da43674bccfabac73b3c0d522c01  Caladea-BoldItalic.ttf
    9c968bf60ba1e851cdfea77c71e3540c57792f77482dd241acc29d1425569c4e  Caladea-Italic.ttf
    d2f6cad33f191e65b68bd74e6d4f7708080a41b32db635866109df3090265d91  Caladea-Regular.ttf

Do not swap in the Google Fonts "Caladea" (OFL): it was redrawn, 275 of its widths differ from these, and resumes would
break lines differently from Word and LibreOffice.

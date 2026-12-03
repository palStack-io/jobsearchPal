"""The headless browser for the morning fill and the careers-page check.

Playwright's own Chromium is used when it is there (servers and Docker download it; it is the tested path).
AUTOAPPLY_CHROMIUM names a system Chromium instead. The desktop app doesn't download Playwright's Chromium (about
150 MB): there the installed Google Chrome is used, then Microsoft Edge, both run headless."""
from __future__ import annotations

import os

FALLBACK_CHANNELS = ("chrome", "msedge")


def _missing(e: Exception) -> bool:
    """Playwright's own browser isn't downloaded (or the named channel isn't installed)."""
    m = str(e)
    return "Executable doesn't exist" in m or "is not found" in m or "not installed" in m


def launch(p, headless: bool = True):
    """A Playwright Browser: the named or downloaded Chromium, else the installed Chrome, else Edge."""
    exe = os.environ.get("AUTOAPPLY_CHROMIUM") or None
    if exe:
        return p.chromium.launch(headless=headless, executable_path=exe)
    try:
        return p.chromium.launch(headless=headless)
    except Exception as first:
        if not _missing(first):
            raise
        for ch in FALLBACK_CHANNELS:
            try:
                return p.chromium.launch(headless=headless, channel=ch)
            except Exception as e:
                if not _missing(e):
                    raise
        raise first

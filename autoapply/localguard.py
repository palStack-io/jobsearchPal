"""Localhost only: the desktop app's dashboard answers only to this computer.

The dashboard listens on 127.0.0.1, but a web page in the person's own browser can still reach it: through DNS
rebinding (a site's name that resolves to 127.0.0.1, so the Host header is that site's name) or by posting a form to
it from another site. With `review.local_only: true` (the desktop app sets it, or `AUTOAPPLY_LOCAL_ONLY=1`), every
request must name this computer as its Host, and a request that changes something, when it says where it came from
(Origin), must come from this computer too. Server installs reached by a Tailscale name or through a proxy leave it off."""
from __future__ import annotations

import os
from urllib.parse import urlsplit

LOCAL_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
SAFE = frozenset({"GET", "HEAD", "OPTIONS"})


def on(raw: dict) -> bool:
    env = os.environ.get("AUTOAPPLY_LOCAL_ONLY", "").strip().lower()
    if env:
        return env in ("1", "true", "yes", "on")
    return bool((raw.get("review") or {}).get("local_only"))


def _name(netloc: str) -> str:
    """The host name in a Host header or an Origin's netloc, with no port: "[::1]:8787" -> "::1"."""
    try:
        return (urlsplit("//" + netloc).hostname or "").lower()
    except ValueError:  # a malformed bracket or port
        return ""


# Browser extensions' own pages (Send to Pal in Chrome or Edge, Firefox, Safari). Web pages can't claim these origins.
EXTENSION_ORIGINS = ("chrome-extension://", "moz-extension://", "safari-web-extension://")


def is_extension(origin: str | None) -> bool:
    return bool(origin) and origin.startswith(EXTENSION_ORIGINS)


def refuse(method: str, host: str | None, origin: str | None) -> str | None:
    """Why this request is refused, or None when it may go on."""
    if _name(host or "") not in LOCAL_NAMES:
        return "this dashboard only answers to this computer (open it at http://127.0.0.1)"
    if method.upper() not in SAFE and origin is not None:
        if origin == "null" or _name(urlsplit(origin).netloc) not in LOCAL_NAMES:
            return "a request from another site was refused"
    return None

"""Signing in to the agent CLIs from the dashboard, for servers where nobody wants to open a terminal.

- Claude: you paste a token from `claude setup-token` (run on any computer with Claude Code). It is saved in
  data/secrets.json as CLAUDE_CODE_OAUTH_TOKEN, checked with one tiny call, and handed to every run.
- Claude on the person's own computer (the desktop app): the page starts `claude setup-token` in a hidden pseudo-terminal,
  the browser opens for the sign-in, and the token it prints is saved the same way, never shown (Phase 3.3).
- Codex: the page starts `codex login --device-auth` here and shows its link and code; you open the link on any
  device, enter the code, and Codex saves its own login (~/.codex/auth.json).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from .prefs import find_cli
from .datefmt import nopad

TOKEN_KEY = "CLAUDE_CODE_OAUTH_TOKEN"
WARN_DAYS = 5  # the brief warns this many days before a browser sign-in runs out
FIX = "run claude setup-token on any computer and paste what it prints on the Setup page (it lasts about a year)"
# What Claude Code says when its sign-in is gone; the run then fails every Claude step until someone signs in again.
AUTH_ERRORS = ("oauth session expired", "failed to authenticate", "invalid api key", "not logged in",
               "please run /login", "oauth token has expired")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
_URL = re.compile(r"https://\S+")
_CODE = re.compile(r"\b[A-Z0-9]{4,5}-[A-Z0-9]{4,5}\b")
CODEX_TIMEOUT = 15 * 60

_lock = threading.RLock()
_codex: dict = {}


def clean_token(raw: str) -> tuple[str | None, str | None]:
    """The token as pasted (spaces and line breaks removed), or a reason it can't be one."""
    tok = re.sub(r"\s", "", raw or "")
    if not tok:
        return None, "Paste the token that claude setup-token printed."
    if not tok.startswith("sk-ant-") or not 20 <= len(tok) <= 500 or not re.fullmatch(r"[A-Za-z0-9_\-]+", tok):
        return None, "That doesn't look like a Claude token (it starts with sk-ant-). Copy the whole line it printed."
    return tok, None


def codex_signed_in() -> bool:
    """CODEX_HOME is the desktop app's own Codex folder; else the usual ~/.codex."""
    base = os.environ.get("CODEX_HOME")
    return (Path(base) if base else Path("~/.codex").expanduser()).joinpath("auth.json").exists()


def _read(proc: subprocess.Popen, state: dict):
    for raw in iter(proc.stdout.readline, ""):
        line = _ANSI.sub("", raw).strip()
        if not line:
            continue
        with _lock:
            state["lines"] = (state["lines"] + [line])[-30:]
            if not state.get("url") and (m := _URL.search(line)):
                state["url"] = m.group(0).rstrip(".,)")
            if not state.get("code") and (m := _CODE.search(line)):
                state["code"] = m.group(0)
    proc.wait()
    with _lock:
        state["exit"] = proc.returncode


def start_codex() -> dict:
    """Starts `codex login --device-auth` unless one is already waiting. Returns the state."""
    exe = find_cli("codex")
    if not exe:
        return {"error": "Codex CLI isn't installed here."}
    with _lock:
        p = _codex.get("proc")
        if p and p.poll() is None and time.time() - _codex["started"] < CODEX_TIMEOUT:
            return codex_state()
        _codex.clear()
        _codex.update(lines=[], started=time.time(), url=None, code=None, exit=None)
        proc = subprocess.Popen([exe, "login", "--device-auth"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, text=True, bufsize=1)
        _codex["proc"] = proc
    threading.Thread(target=_read, args=(proc, _codex), daemon=True).start()
    return codex_state()


def codex_state() -> dict:
    with _lock:
        p = _codex.get("proc")
        if p and p.poll() is None and time.time() - _codex.get("started", 0) > CODEX_TIMEOUT:
            p.kill()
        running = bool(p and p.poll() is None)
        return {"running": running, "url": _codex.get("url"), "code": _codex.get("code"),
                "exit": _codex.get("exit"), "lines": list(_codex.get("lines") or [])[-8:],
                "signed_in": codex_signed_in()}


def cancel_codex():
    with _lock:
        p = _codex.get("proc")
        if p and p.poll() is None:
            p.kill()


def is_auth_error(text: str) -> bool:
    t = (text or "").lower()
    return any(a in t for a in AUTH_ERRORS)


def claude_login(home: Path | None = None, now: datetime | None = None) -> dict:
    """How Claude Code is signed in on this machine, and when that ends.

    A browser /login (~/.claude/.credentials.json on Linux) keeps working only until its refresh token runs out,
    about 30 days after signing in; then every Claude step fails with "OAuth session expired" (the ubuntu server,
    2026-11-28: email sorting, the coach and drafts all stopped). A `claude setup-token` token lasts about a year.
    state: token (setup-token saved or in .env), ok, expiring (within WARN_DAYS), expired, or none.
    'ends' is the end date when the login file says one, else None (macOS keeps it in the keychain)."""
    if os.environ.get(TOKEN_KEY):
        return {"state": "token", "ends": None, "days": None}
    cfg_dir = os.environ.get("CLAUDE_CONFIG_DIR") if home is None else None  # the desktop app's own Claude folder
    home = home or Path.home()
    now = now or datetime.now()
    creds, account = ((Path(cfg_dir) / ".credentials.json", Path(cfg_dir) / ".claude.json") if cfg_dir
                      else (home / ".claude" / ".credentials.json", home / ".claude.json"))
    try:
        oauth = json.loads(creds.read_text()).get("claudeAiOauth") or {}
    except (OSError, ValueError, AttributeError):
        oauth = None
    if oauth is None:  # ~/.claude.json exists after the first start, signed in or not; it names an account only after /login
        try:
            signed = bool(json.loads(account.read_text()).get("oauthAccount"))
        except (OSError, ValueError, AttributeError):
            signed = False
        return {"state": "ok" if signed else "none", "ends": None, "days": None}
    ms = oauth.get("refreshTokenExpiresAt")
    if not isinstance(ms, (int, float)) or ms <= 0:
        return {"state": "ok" if oauth.get("refreshToken") or oauth.get("accessToken") else "none", "ends": None, "days": None}
    ends = datetime.fromtimestamp(ms / 1000)
    days = (ends - now).total_seconds() / 86400
    state = "expired" if days <= 0 else "expiring" if days <= WARN_DAYS else "ok"
    return {"state": state, "ends": ends, "days": days}


def login_warning(home: Path | None = None, now: datetime | None = None) -> str | None:
    """One line for the brief when Claude's sign-in has run out or is about to, else None."""
    lg = claude_login(home, now)
    if lg["state"] == "expired":
        return (f"Claude's sign-in on this server ran out on {nopad(lg['ends'], '%b %-d')}, so email sorting, the coach and the "
                f"drafts can't run. To fix it, {FIX}.")
    if lg["state"] == "expiring":
        return (f"Claude's sign-in on this server runs out on {nopad(lg['ends'], '%b %-d')}. After that, email sorting, the "
                f"coach and the drafts stop. To keep them going, {FIX}.")
    return None


# ---------- Claude's setup-token in a hidden terminal (the desktop app) ----------
# `claude setup-token` needs a terminal. On the person's own computer it opens their browser, the sign-in comes back to
# it on localhost, and it prints a token that lasts about a year. Here it runs in a pseudo-terminal nobody sees; the page
# shows the link too (in case no browser opened) and a box for the code when someone signs in on another device.
# Mac and Linux: the pty module. Windows: ConPTY through pywinpty (Phase 4.1). Both sit behind _Term.

SETUP_TIMEOUT = 10 * 60
_TOKEN = re.compile(r"sk-ant-oat01-[A-Za-z0-9_\-]{20,}")
_claude: dict = {}
COLS, ROWS = 1000, 50  # wide: the token never wraps


class _Term:
    """A program in a terminal nobody sees: read, write, poll, kill. pty on Mac and Linux, ConPTY on Windows."""

    def __init__(self, argv: list[str], env: dict):
        self.win = os.name == "nt"
        if self.win:
            from winpty import PtyProcess  # pywinpty: the Windows app bundles it
            self.p = PtyProcess.spawn(argv, env=env, dimensions=(ROWS, COLS))
            return
        import fcntl
        import pty
        import struct
        import termios
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        self.p = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, env=env,
                                  start_new_session=True, close_fds=True)
        os.close(slave)
        self.fd = master

    def read(self) -> str | None:
        """Some output, or None when the program is done."""
        if self.win:
            try:
                return self.p.read(4096) or ""
            except EOFError:
                return None
        try:
            chunk = os.read(self.fd, 4096)
        except OSError:  # the other end closed
            return None
        return chunk.decode("utf-8", "replace") if chunk else None  # UTF-8, spinner glyphs included (spike c)

    def write(self, text: str) -> None:
        if self.win:
            self.p.write(text)
        else:
            os.write(self.fd, text.encode())

    def poll(self) -> int | None:
        if self.win:
            return None if self.p.isalive() else (self.p.exitstatus if self.p.exitstatus is not None else -1)
        return self.p.poll()

    def kill(self) -> None:
        if self.win:
            self.p.terminate(force=True)
        else:
            self.p.kill()

    def finish(self) -> int:
        if self.win:
            while self.p.isalive():
                time.sleep(0.1)
            return self.p.exitstatus if self.p.exitstatus is not None else -1
        self.p.wait()
        try:
            os.close(self.fd)
        except OSError:
            pass
        return self.p.returncode


def setup_supported() -> bool:
    if os.name == "nt":
        try:
            import winpty  # noqa: F401
        except ImportError:
            return False
    return bool(find_cli("claude"))


def find_token(text: str) -> str | None:
    """The token in what the CLI printed, escape codes out. The terminal is 1000 columns wide so it never wraps; joining
    lines instead would glue the next line's words onto it. Only a whole line (the token ends where the line does)."""
    lines = re.split(r"[\r\n]+", _ANSI.sub("", text))
    for line in lines[:-1]:  # finished lines only: the last one may still be arriving
        m = _TOKEN.search(line)
        if m and not line[m.end():].strip():
            return m.group(0)
    return None


def _running(t) -> bool:
    return bool(t and t.poll() is None)


def start_claude_setup(on_token, exe: str | list[str] | None = None, env: dict | None = None) -> dict:
    """Starts `claude setup-token` in a hidden terminal unless one is already going. on_token(token) runs once, in the
    reader thread, when the token appears; its return (a message) goes into the state. Returns the state.
    exe: the claude program, or a whole command (tests run a fake under the real terminal)."""
    exe = exe or find_cli("claude")
    if not exe:
        return {"error": "Claude Code isn't on this computer yet."}
    with _lock:
        t = _claude.get("term")
        if _running(t) and time.time() - _claude["started"] < SETUP_TIMEOUT:
            return claude_setup_state()
        _claude.clear()
        _claude.update(started=time.time(), url=None, exit=None, done=False, message=None, lines=[])
        e = dict(os.environ if env is None else env)
        e.setdefault("TERM", "xterm-256color")
        try:
            t = _Term(list(exe) if isinstance(exe, list) else [exe, "setup-token"], e)
        except (OSError, ImportError) as err:
            return {"error": f"Couldn't start Claude Code's sign-in ({err.__class__.__name__}). Paste a token instead."}
        _claude["term"] = t
    threading.Thread(target=_read_term, args=(t, on_token), daemon=True).start()
    return claude_setup_state()


def _read_term(t: _Term, on_token):
    buf = ""
    while True:
        chunk = t.read()
        if chunk is None:
            break
        buf = (buf + chunk)[-20000:]
        with _lock:
            clean = _ANSI.sub("", buf)
            if not _claude.get("url") and (m := _URL.search(clean)):
                _claude["url"] = m.group(0).rstrip(".,)")
            _claude["lines"] = [ln.strip() for ln in clean.splitlines() if ln.strip() and "sk-ant-" not in ln][-6:]
            done = _claude.get("done")
        tok = None if done else find_token(buf)
        if tok:
            with _lock:
                _claude["done"] = True
            try:
                msg = on_token(tok)
            except Exception as e:  # noqa: BLE001  saving failed: say so, never the token
                msg = f"Not saved: {e.__class__.__name__}"
            with _lock:
                _claude["message"] = msg
            buf = buf.replace(tok, "")
    code = t.finish()
    with _lock:
        _claude["exit"] = code


def claude_setup_state() -> dict:
    """What the page shows. Never the token."""
    with _lock:
        t = _claude.get("term")
        if _running(t) and time.time() - _claude.get("started", 0) > SETUP_TIMEOUT:
            t.kill()
        return {"running": _running(t), "url": _claude.get("url"), "done": bool(_claude.get("done")),
                "message": _claude.get("message"), "exit": _claude.get("exit"),
                "lines": list(_claude.get("lines") or [])}


def claude_setup_code(code: str) -> bool:
    """The code from the paste-the-code link (signing in on another device), typed into the hidden terminal."""
    code = re.sub(r"\s", "", code or "")
    if not code or len(code) > 400 or not re.fullmatch(r"[A-Za-z0-9#_\-]+", code):
        return False
    with _lock:
        t = _claude.get("term")
        if not _running(t):
            return False
        t.write(code + "\r")
    return True


def cancel_claude_setup():
    with _lock:
        t = _claude.get("term")
        if _running(t):
            t.kill()

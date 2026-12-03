"""The desktop app's work folder: where the morning run and the agents work, kept in step with the app (Phase 3.2).

Layout (decided 2026-12-02, spec "Builder check" 1 and 3):
- The work folder is in the app's data place: `~/Library/Application Support/jobsearchPal` on a Mac,
  `%LOCALAPPDATA%\\jobsearchPal` on Windows, `~/.local/share/jobsearchPal` elsewhere. It holds config.yaml, the
  database and logs (`data/`), the person's files (`materials/`) and the agent rules. iCloud and OneDrive don't sync it,
  so they can't evict or fork the database.
- `Documents/jobsearchPal` is what people open: two links, "Your files" (materials/) and "Applications" (the tailored
  resumes and letters), plus a short note. Links keep every path the app and the agents use unchanged.
- On every launch (install and update) the app copies its agent rules into the work folder: CLAUDE.md, AGENTS.md,
  prompts/ and .claude/settings.json, with `python3` and `soffice` taken out of the allow list (on a clean Mac either
  opens the developer-tools dialog). It never touches CLAUDE.local.md, config.yaml, profile.yaml or materials/.
- `bin/` in the work folder holds the `autoapply` shim (calls the app's own executable with this folder's config) and,
  on a Mac, a `git` stub that fails quietly (Claude Code runs git at start; the real one would open that dialog).
  The morning run puts `bin/` first on the agents' PATH.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from pathlib import Path

NAME = "jobsearchPal"
AGENT_FILES = ("CLAUDE.md", "AGENTS.md", "prompts", ".claude/settings.json")
DROP_FROM_ALLOW = ("Bash(python3", "Bash(soffice")  # prefixes: python3:*, soffice --headless ...
APP_DENY = ("Read(data/agent-config/**)", "Edit(data/agent-config/**)", "Read(data/secrets.json)",
            "Edit(data/secrets.json)")
LINKS = {"Your files": Path("materials"), "Applications": Path("data") / "applications"}
MANIFEST = Path("data") / "app-files.json"
NOTE = """This folder is jobsearchPal's, for you.

- Your files: your resume and the notes about you. Add or replace them here.
- Applications: one folder per job, with the tailored resume, cover letter and notes.

The app keeps its own working files elsewhere, so this folder can be backed up or synced safely.
"""


# ---------- where things are ----------

def app_home(platform: str | None = None, env: dict | None = None, home: Path | None = None) -> Path:
    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = home or Path.home()
    if platform == "darwin":
        return home / "Library" / "Application Support" / NAME
    if platform.startswith("win"):
        base = env.get("LOCALAPPDATA")
        return (Path(base) if base else home / "AppData" / "Local") / NAME
    base = env.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / NAME


def documents_folder(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Documents" / NAME


def source_dir() -> Path:
    """Where the app's own copies of the agent rules are: the frozen bundle, or this checkout."""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else Path(__file__).resolve().parent.parent


# ---------- the agent rules ----------

def app_settings_json(text: str) -> str:
    """The repo's .claude/settings.json for the app: the allow list without python3 or soffice, and the agents kept out
    of their own sign-in files and the saved secrets."""
    d = json.loads(text)
    allow = d.get("permissions", {}).get("allow", [])
    d["permissions"]["allow"] = [a for a in allow if not a.startswith(DROP_FROM_ALLOW)]
    deny = d["permissions"].setdefault("deny", [])
    for rule in APP_DENY:  # the agents' own sign-ins live in the work folder in the app
        if rule not in deny:
            deny.append(rule)
    return json.dumps(d, indent=2) + "\n"


def _files(src: Path) -> dict[str, bytes]:
    """Relative path (posix) -> the bytes to write, for every agent file the app ships."""
    out: dict[str, bytes] = {}
    for name in AGENT_FILES:
        p = src / name
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.name.startswith("."):
                    out[f.relative_to(src).as_posix()] = f.read_bytes()
        elif p.is_file():
            data = p.read_bytes()
            if name == ".claude/settings.json":
                data = app_settings_json(data.decode()).encode()
            out[name] = data
    return out


def sync(root: Path, src: Path | None = None) -> list[str]:
    """Copies the app's agent rules into the work folder; removes ones a newer app no longer ships. Returns what
    changed. A work folder that is the source itself (a checkout run as `autoapply app --folder .`) is left alone."""
    src = Path(src or source_dir())
    root = Path(root)
    if src.resolve() == root.resolve():
        return []
    files = _files(src)
    if not files:
        return []
    changed = []
    for rel, data in files.items():
        dest = root / rel
        try:
            same = dest.read_bytes() == data
        except OSError:
            same = False
        if not same:
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".new")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
            changed.append(rel)
    man = root / MANIFEST
    try:
        before = json.loads(man.read_text()).get("files", {})
    except (OSError, ValueError, AttributeError):
        before = {}
    for rel in before:
        if rel not in files and _inside_shipped(rel):
            (root / rel).unlink(missing_ok=True)
            changed.append(rel)
    man.parent.mkdir(parents=True, exist_ok=True)
    man.write_text(json.dumps({"files": {k: hashlib.sha256(v).hexdigest()[:16] for k, v in files.items()}},
                              indent=1, sort_keys=True))
    return changed


def _inside_shipped(rel: str) -> bool:
    """Only files under what the app ships are ever removed (never the person's own)."""
    return any(rel == n or rel.startswith(n + "/") for n in AGENT_FILES)


# ---------- the shim on the agents' PATH ----------

def bin_dir(root: Path) -> Path:
    return Path(root) / "bin"


def _sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def write_shims(root: Path, command: list[str], platform: str | None = None) -> list[Path]:
    """`autoapply` (and `autoapply.cmd` on Windows) running `command` with this work folder's config; a failing `git`
    on a Mac. Rewritten when the app moves."""
    platform = platform or sys.platform
    b = bin_dir(root)
    b.mkdir(parents=True, exist_ok=True)
    cfg = str(Path(root) / "config.yaml")
    written = []
    if platform.startswith("win"):
        args = " ".join(f'"{a}"' for a in [*command, "--config", cfg])
        written.append(_write(b / "autoapply.cmd", f"@echo off\r\n{args} %*\r\n", executable=False))
    else:
        args = " ".join(_sh_quote(a) for a in [*command, "--config", cfg])
        written.append(_write(b / "autoapply", f'#!/bin/sh\nexec {args} "$@"\n', executable=True))
    if platform == "darwin":
        # Claude Code runs `git rev-parse` at start; on a Mac without the developer tools /usr/bin/git opens an
        # install dialog. This one just fails, and the session carries on (spike a, trap 2).
        written.append(_write(b / "git", "#!/bin/sh\nexit 1\n", executable=True))
    return written


def _write(p: Path, text: str, executable: bool) -> Path:
    if not p.exists() or p.read_text() != text:
        p.write_text(text)
    if executable:
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return p


# ---------- Documents/jobsearchPal ----------

def link_documents(root: Path, docs: Path | None = None, platform: str | None = None) -> Path | None:
    """Documents/jobsearchPal with links into the work folder. Returns the folder, or None when links can't be made
    there (then "Open your folder" opens materials/ itself). Never replaces anything the person put there."""
    platform = platform or sys.platform
    docs = Path(docs or documents_folder())
    try:
        docs.mkdir(parents=True, exist_ok=True)
        for name, rel in LINKS.items():
            target = Path(root) / rel
            target.mkdir(parents=True, exist_ok=True)
            link = docs / name
            if link.is_symlink() or _is_junction(link):
                if Path(os.path.realpath(link)) == Path(os.path.realpath(target)):
                    continue
                _unlink_link(link)  # a link from an older place: point it here
            elif link.exists():
                continue  # the person's own folder of that name: leave it
            _make_link(target, link, platform)
        note = docs / "About this folder.txt"
        if not note.exists():
            note.write_text(NOTE)
        return docs
    except OSError:
        return None


def _is_junction(p: Path) -> bool:
    try:
        return bool(getattr(os.path, "isjunction", lambda _: False)(p))
    except OSError:
        return False


def _unlink_link(p: Path) -> None:
    if _is_junction(p):
        os.rmdir(p)
    else:
        p.unlink()


def _make_link(target: Path, link: Path, platform: str) -> None:
    if platform.startswith("win"):
        import _winapi  # a directory junction: no admin rights or developer mode needed, unlike a symlink
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def prepare(root: Path, command: list[str]) -> Path | None:
    """Everything above, on each launch. Returns the Documents folder (or None). A work folder named by
    AUTOAPPLY_APP_ROOT (tests, a second copy) never touches Documents: it would repoint the person's real links at it."""
    sync(root)
    write_shims(root, command)
    if os.environ.get("AUTOAPPLY_APP_ROOT"):
        return None
    return link_documents(root)

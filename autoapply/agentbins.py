"""The desktop app's own copies of the agent CLIs: pinned downloads with checksums (Phase 3.3).

No `curl | bash` or `irm | iex` (antivirus flags them, and they install whatever is newest). The app downloads one
tested version of each into its data folder (AUTOAPPLY_AGENTS_DIR), checks the SHA-256 as it comes, and puts that
folder on PATH, so `find_cli`, the morning run and the one-call paths all find them with no other change. Their own
auto-updaters stay off (DISABLE_AUTOUPDATER for Claude Code, `check_for_update_on_startup = false` for Codex); a new
app release moves the pins.

- Claude Code: the native binary from downloads.claude.ai, SHA-256 from that version's manifest.json.
- Codex CLI: the GitHub release archive (one binary inside), SHA-256 from the release's asset digest. Mac only: on
  Windows people who use ChatGPT are shown how to install it themselves (decided 2026-12-02).
- Git for Windows (PortableGit), on Windows only, before Claude Code: Claude runs its tools through Git Bash.

Moving a pin: `claude-code-releases/stable` names the version, `<version>/manifest.json` has the checksums; for Codex,
`gh api repos/openai/codex/releases/latest` lists each asset's `digest`.
"""
from __future__ import annotations

import os
import platform as _platform
import shutil
import stat
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

from .office import DownloadError, fetch

CLAUDE_VERSION = "2.1.332"  # `stable` on 2026-12-02
CLAUDE = {  # platform -> sha256 (manifest.json, 2026-12-02)
    "darwin-arm64": "5b8214f8f082f3187420b27b4063b9b4f4d9412cd66ea436d6d1966ad582700f",
    "darwin-x64": "3ceb285194091d45b150561ac5d58ab5a58cddcdc6d086f883039a652c037cfa",
    "win32-x64": "e6652f9170a07df45f1db3e0520f1df0f7b385181ff74f70f49398a67b5fd320",
    "win32-arm64": "3e5f5a60279364592f2be7b35a7812f8474e5c8ac809203ceb0a4b12bcd02f32",
}
CODEX_VERSION = "0.173.0"  # rust-v0.173.0, latest on 2026-12-02
CODEX = {  # platform -> (release asset, sha256 digest)
    "darwin-arm64": ("codex-aarch64-apple-darwin.tar.gz",
                     "b86f5558ea21fbbbbd17bab6144484ef22988cc9cefb3e58e2d438b463ad949e"),
    "darwin-x64": ("codex-x86_64-apple-darwin.tar.gz",
                   "3e12f3da9e9fadfabaf1985b27dc7fd6f320a015f5f807670d71cdc4d033f3db"),
}
# Claude Code on Windows runs its tools through Git Bash. PortableGit (MinGit has no bash.exe), unpacked into the agents
# folder; CLAUDE_CODE_GIT_BASH_PATH points Claude at it. Self-extracting 7z: `-y -o<dir>` unpacks without asking.
GIT_VERSION = "2.56.1.2"  # v2.56.1.windows.2, latest on 2026-12-02
GIT = {"win32-x64": ("PortableGit-2.56.1.2-64-bit.7z.exe",
                     "61c3b2828a05e801c8b0f70abfd6df3d8af8c25dfd117d96aadb28f6f326f391")}
NAMES = ("claude", "codex")


def platform_key(system: str | None = None, machine: str | None = None) -> str | None:
    system = system or sys.platform
    m = (machine or _platform.machine()).lower()
    arm = m in ("arm64", "aarch64")
    if system == "darwin":
        return "darwin-arm64" if arm else "darwin-x64"
    if system.startswith("win"):
        return "win32-arm64" if arm else "win32-x64"
    return None  # Linux and servers install the CLIs themselves


def home() -> Path | None:
    v = os.environ.get("AUTOAPPLY_AGENTS_DIR")
    return Path(v) if v else None


def exe_name(name: str, system: str | None = None) -> str:
    return name + (".exe" if (system or sys.platform).startswith("win") else "")


def own(name: str, dest: Path | None = None) -> Path | None:
    known = next((n for n in NAMES if n == name), None)  # the path is built from our own names, never from the request
    d = dest or home()
    if d is None or known is None:
        return None
    p = d / exe_name(known)
    return p if p.is_file() else None


def offered(name: str, key: str | None = "this computer") -> bool:
    """Whether the app can download this CLI on this computer (or for a platform key; None: nowhere)."""
    key = platform_key() if key == "this computer" else key
    if key is None:
        return False
    return key in (CLAUDE if name == "claude" else CODEX)


def claude_url(key: str) -> str:
    return f"https://downloads.claude.ai/claude-code-releases/{CLAUDE_VERSION}/{key}/{exe_name('claude', key)}"


def codex_url(key: str) -> str:
    return f"https://github.com/openai/codex/releases/download/rust-v{CODEX_VERSION}/{CODEX[key][0]}"


def git_url(key: str) -> str:
    return f"https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/{GIT[key][0]}"


def git_bash(dest: Path | None = None) -> Path | None:
    d = dest or home()
    return d / "git" / "bin" / "bash.exe" if d else None


def ensure_git(dest: Path, key: str, progress=None) -> Path:
    """PortableGit for Claude Code on Windows, once. Returns bash.exe."""
    bash = git_bash(dest)
    if bash.is_file():
        return bash
    if key not in GIT:
        raise DownloadError("Claude Code needs Git for Windows here; install it from git-scm.com, then try again")
    part = Path(tempfile.mkdtemp(prefix=".git-", dir=dest))
    try:
        sfx = part / GIT[key][0]
        if not fetch(git_url(key), sfx, GIT[key][1], progress, what="Git for Windows"):
            raise DownloadError(f"Git for Windows {GIT_VERSION} isn't at its download address any more")
        import subprocess
        out = part / "git"
        r = subprocess.run([str(sfx), "-y", f"-o{out}"], capture_output=True, timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode or not (out / "bin" / "bash.exe").is_file():
            raise DownloadError("Git for Windows was downloaded but didn't unpack")
        shutil.rmtree(dest / "git", ignore_errors=True)
        os.replace(out, dest / "git")
        return bash
    finally:
        shutil.rmtree(part, ignore_errors=True)


def _executable(p: Path) -> None:
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def download(name: str, dest: Path | None = None, progress=None) -> str:
    """Fetch the pinned CLI into the app's agents folder and return its path. Already there: returned at once."""
    dest = dest or home()
    if dest is None:
        raise DownloadError("no folder for the AI tools (AUTOAPPLY_AGENTS_DIR is not set)")
    if name not in NAMES:
        raise DownloadError(f"unknown tool {name}")
    key = platform_key()
    if not offered(name, key):
        raise DownloadError(f"jobsearchPal doesn't download {name} on this computer; install it yourself")
    dest.mkdir(parents=True, exist_ok=True)
    if name == "claude" and key.startswith("win32"):
        ensure_git(dest, key, progress)  # first: without Git Bash, Claude Code on Windows can't run its tools
    have = own(name, dest)
    if have:
        return str(have)
    part = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=dest))
    try:
        if name == "claude":
            got = part / exe_name("claude", key)
            if not fetch(claude_url(key), got, CLAUDE[key], progress, what="Claude Code"):
                raise DownloadError(f"Claude Code {CLAUDE_VERSION} isn't at its download address any more")
        else:
            archive = part / CODEX[key][0]
            if not fetch(codex_url(key), archive, CODEX[key][1], progress, what="Codex"):
                raise DownloadError(f"Codex {CODEX_VERSION} isn't at its download address any more")
            got = _untar_one(archive, part)
        _executable(got)
        final = dest / exe_name(name, key)
        os.replace(got, final)
        if name == "codex":
            quiet_codex_updates()
        return str(final)
    finally:
        shutil.rmtree(part, ignore_errors=True)


def _untar_one(archive: Path, into: Path) -> Path:
    """The release archive holds one file, the binary (named for its platform)."""
    with tarfile.open(archive) as t:
        files = [m for m in t.getmembers() if m.isfile()]
        if len(files) != 1 or not Path(files[0].name).name.startswith("codex"):
            raise DownloadError("the Codex download didn't hold what was expected")
        m = files[0]
        m.name = "codex.bin"  # flat, whatever path it had inside
        t.extract(m, into, filter="data")
    return into / "codex.bin"


def quiet_codex_updates() -> None:
    """Codex checks for a newer version at start; the app pins it instead."""
    ch = os.environ.get("CODEX_HOME")
    if not ch:
        return
    cfg = Path(ch) / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    text = cfg.read_text() if cfg.exists() else ""
    if "check_for_update_on_startup" not in text:
        cfg.write_text("check_for_update_on_startup = false\n" + text)


# ---------- a download in the background, for the dashboard ----------

_lock = threading.Lock()
_state: dict[str, dict] = {}


def start(name: str) -> dict:
    with _lock:
        st = _state.get(name)
        if st and st.get("running"):
            return dict(st)
        _state[name] = {"running": True, "done": 0, "total": 0, "path": None, "error": None}

    def run():
        def prog(done, total):
            with _lock:
                _state[name].update(done=done, total=total)
        try:
            p = download(name, progress=prog)
            with _lock:
                _state[name].update(running=False, path=p)
        except (DownloadError, OSError) as e:
            with _lock:
                _state[name].update(running=False, error=str(e))
    threading.Thread(target=run, name=f"get-{name}", daemon=True).start()
    return state(name)


def state(name: str) -> dict:
    with _lock:
        st = dict(_state.get(name) or {"running": False, "done": 0, "total": 0, "path": None, "error": None})
    if not st["path"] and own(name):
        st["path"] = str(own(name))
    return st


def app_env(root: Path, env: dict | None = None) -> dict:
    """What the desktop app sets for itself and every program it starts: its own tools folder first on PATH, the
    agents' own config folders (so the person's own Claude plugins and hooks can't ride along: spike a, trap 3), and
    no self-updating CLIs. Returns the changes."""
    env = os.environ if env is None else env
    tools = Path(root) / "tools"
    changes = {
        "AUTOAPPLY_DESKTOP": "1",
        "AUTOAPPLY_AGENTS_DIR": str(tools / "agents"),
        "AUTOAPPLY_OFFICE_DIR": str(tools / "libreoffice"),
        "CLAUDE_CONFIG_DIR": str(Path(root) / "data" / "agent-config" / "claude"),
        "CODEX_HOME": str(Path(root) / "data" / "agent-config" / "codex"),
        "DISABLE_AUTOUPDATER": "1",
    }
    if sys.platform.startswith("win"):
        changes["CLAUDE_CODE_GIT_BASH_PATH"] = str(tools / "agents" / "git" / "bin" / "bash.exe")
    for k, v in changes.items():
        env.setdefault(k, v)
    path = env.get("PATH", "")
    first = env["AUTOAPPLY_AGENTS_DIR"]
    if first not in path.split(os.pathsep):
        path = os.pathsep.join([first, path]) if path else first
    npm = os.path.join(env["APPDATA"], "npm") if sys.platform.startswith("win") and env.get("APPDATA") else None
    if npm and npm not in path.split(os.pathsep):  # Codex installed with npm after the app started (Windows)
        path = os.pathsep.join([path, npm])
    env["PATH"] = path
    return changes

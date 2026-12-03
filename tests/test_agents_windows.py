"""Claude Code and Codex on Windows (Phase 4.1), checked on any system with fakes: PortableGit before Claude Code,
Git Bash's path for Claude, npm's folder on PATH, and the "install Codex yourself" steps."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from autoapply import agentbins, office
from test_app_windows import windows  # noqa: F401  (the fixture)
from test_setup import fresh  # noqa: F401  (the fixture)


# ---------- Git Bash for Claude Code ----------

def test_claude_on_windows_gets_git_first(monkeypatch, tmp_path):
    monkeypatch.setattr(agentbins, "platform_key", lambda *a: "win32-x64")
    monkeypatch.setattr(sys, "platform", "win32")
    order = []

    def fetch(url, to, want, progress, what=""):
        order.append(what)
        to.write_bytes(b"x")
        return True

    def sfx(cmd, **kw):  # the self-extracting PortableGit: `-y -o<dir>`
        out = Path(cmd[2][2:])
        (out / "bin").mkdir(parents=True)
        (out / "bin" / "bash.exe").write_text("")
        assert cmd[1] == "-y" and kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(agentbins, "fetch", fetch)
    monkeypatch.setattr(subprocess, "run", sfx)
    p = agentbins.download("claude", tmp_path)
    assert order == ["Git for Windows", "Claude Code"] and p.endswith("claude.exe")
    assert (tmp_path / "git" / "bin" / "bash.exe").is_file()
    assert agentbins.download("claude", tmp_path) == p and order == ["Git for Windows", "Claude Code"]  # both kept


def test_git_that_doesnt_unpack_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(agentbins, "fetch", lambda url, to, want, progress, what="": to.write_bytes(b"x") or True)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2))
    with pytest.raises(office.DownloadError, match="didn't unpack"):
        agentbins.ensure_git(tmp_path, "win32-x64")
    assert not (tmp_path / "git").exists()


def test_app_env_on_windows(windows, tmp_path):  # noqa: F811
    env = {"PATH": str(tmp_path / "Windows"), "APPDATA": str(tmp_path / "Roaming")}  # no "C:": ":" splits PATH off Windows
    agentbins.app_env(tmp_path, env)
    assert env["CLAUDE_CODE_GIT_BASH_PATH"] == str(tmp_path / "tools" / "agents" / "git" / "bin" / "bash.exe")
    parts = env["PATH"].split(os.pathsep)
    assert parts[0] == str(tmp_path / "tools" / "agents")
    assert parts[-1] == os.path.join(str(tmp_path / "Roaming"), "npm")


# ---------- the Setup page on Windows ----------

def test_windows_setup_shows_how_to_install_codex(fresh, monkeypatch):  # noqa: F811
    _, c = fresh
    monkeypatch.setenv("AUTOAPPLY_DESKTOP", "1")
    monkeypatch.setattr(agentbins, "platform_key", lambda *a: "win32-x64")
    from autoapply import prefs
    monkeypatch.setattr(prefs, "find_cli", lambda name: None)
    page = c.get("/setup").text
    assert "Get Claude Code" in page and "Get Codex" not in page
    assert "npm install -g @openai/codex" in page

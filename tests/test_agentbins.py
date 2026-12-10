"""The desktop app's pinned agent CLIs (agentbins, Phase 3.3). Nothing here downloads anything: the fetch is a fake."""
import io
import json
import os
import sys
import tarfile
import time
from pathlib import Path

import pytest

from autoapply import agentbins, agentlogin, office


# ---------- pins ----------

def test_platform_keys():
    assert agentbins.platform_key("darwin", "arm64") == "darwin-arm64"
    assert agentbins.platform_key("darwin", "x86_64") == "darwin-x64"
    assert agentbins.platform_key("win32", "AMD64") == "win32-x64"
    assert agentbins.platform_key("win32", "ARM64") == "win32-arm64"
    assert agentbins.platform_key("linux", "x86_64") is None


def test_what_is_offered_where():
    assert agentbins.offered("claude", "darwin-arm64") and agentbins.offered("claude", "win32-x64")
    assert agentbins.offered("codex", "darwin-arm64")
    assert not agentbins.offered("codex", "win32-x64")  # Windows: people install Codex themselves (2026-12-02)
    assert not agentbins.offered("claude", None)


def test_pins_are_whole():
    for sha in [*agentbins.CLAUDE.values(), *(s for _, s in agentbins.CODEX.values())]:
        assert len(sha) == 64 and int(sha, 16) >= 0
    assert agentbins.claude_url("win32-x64").endswith(f"/{agentbins.CLAUDE_VERSION}/win32-x64/claude.exe")
    assert agentbins.codex_url("darwin-arm64").endswith(f"rust-v{agentbins.CODEX_VERSION}/codex-aarch64-apple-darwin.tar.gz")


# ---------- downloads (fake fetch) ----------

@pytest.fixture
def mac(monkeypatch, tmp_path):
    monkeypatch.setattr(agentbins, "platform_key", lambda *a: "darwin-arm64")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("AUTOAPPLY_AGENTS_DIR", str(tmp_path / "agents"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    return tmp_path / "agents"


def test_claude_download_is_checked_and_kept(mac, monkeypatch):
    seen = []

    def fetch(url, to, want, progress, what="LibreOffice"):
        seen.append((url, want, what))
        to.write_bytes(b"#!/bin/sh\necho claude\n")
        return True
    monkeypatch.setattr(agentbins, "fetch", fetch)
    p = Path(agentbins.download("claude"))
    assert p == mac / "claude" and os.access(p, os.X_OK)
    assert seen == [(agentbins.claude_url("darwin-arm64"), agentbins.CLAUDE["darwin-arm64"], "Claude Code")]
    assert agentbins.download("claude") == str(p) and len(seen) == 1  # already there: no second download
    assert not [x for x in mac.iterdir() if x.name.startswith(".")]  # the scratch folder is gone


def _tar(files: dict) -> bytes:
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return b.getvalue()


def test_codex_comes_out_of_its_archive_with_updates_off(mac, monkeypatch, tmp_path):
    monkeypatch.setattr(agentbins, "fetch",
                        lambda url, to, want, progress, what="": to.write_bytes(_tar({"codex-aarch64-apple-darwin": b"bin"})) or True)
    p = Path(agentbins.download("codex"))
    assert p == mac / "codex" and p.read_bytes() == b"bin" and os.access(p, os.X_OK)
    assert "check_for_update_on_startup = false" in (tmp_path / "codex-home" / "config.toml").read_text()


@pytest.mark.parametrize("files", [{"codex": b"1", "extra": b"2"}, {"../../evil": b"x"}])
def test_an_unexpected_archive_is_refused(mac, monkeypatch, files):
    monkeypatch.setattr(agentbins, "fetch", lambda url, to, want, progress, what="": to.write_bytes(_tar(files)) or True)
    with pytest.raises(office.DownloadError):
        agentbins.download("codex")
    assert not (mac / "codex").exists()


def test_a_bad_checksum_leaves_nothing(mac, monkeypatch):
    def fetch(url, to, want, progress, what=""):
        raise office.DownloadError(f"the {what} download didn't match its checksum, so it was thrown away")
    monkeypatch.setattr(agentbins, "fetch", fetch)
    with pytest.raises(office.DownloadError, match="Claude Code download didn't match"):
        agentbins.download("claude")
    assert list(mac.iterdir()) == []


def test_no_codex_download_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(agentbins, "platform_key", lambda *a: "win32-x64")
    with pytest.raises(office.DownloadError, match="install it yourself"):
        agentbins.download("codex", tmp_path)


def test_background_download_reports_progress_then_the_path(mac, monkeypatch):
    def fetch(url, to, want, progress, what=""):
        progress(5, 10)
        to.write_bytes(b"x")
        return True
    monkeypatch.setattr(agentbins, "fetch", fetch)
    agentbins._state.clear()
    agentbins.start("claude")
    for _ in range(50):
        st = agentbins.state("claude")
        if not st["running"]:
            break
        time.sleep(0.05)
    assert st["path"] == str(mac / "claude") and st["error"] is None and st["total"] == 10


# ---------- the app's environment ----------

def test_only_our_own_tool_names_make_a_path(tmp_path):
    (tmp_path / agentbins.exe_name("claude")).write_text("")
    assert agentbins.own("claude", tmp_path) == tmp_path / agentbins.exe_name("claude")
    for bad in ("../claude", "/etc/passwd", "claude/../../x", ""):
        assert agentbins.own(bad, tmp_path) is None


def test_app_env_puts_its_tools_first_and_keeps_agents_apart(tmp_path):
    env = {"PATH": "/usr/bin", "CODEX_HOME": "/kept"}
    agentbins.app_env(tmp_path, env)
    assert env["PATH"].split(os.pathsep)[0] == str(tmp_path / "tools" / "agents")
    assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "data" / "agent-config" / "claude")
    assert env["CODEX_HOME"] == "/kept"  # set already: left alone
    assert env["DISABLE_AUTOUPDATER"] == "1" and env["AUTOAPPLY_DESKTOP"] == "1"
    agentbins.app_env(tmp_path, env)
    assert env["PATH"].count(str(tmp_path / "tools" / "agents")) == 1


def test_sign_in_state_follows_the_apps_own_folders(tmp_path, monkeypatch):
    monkeypatch.delenv(agentlogin.TOKEN_KEY, raising=False)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "cx"))
    assert not agentlogin.codex_signed_in()
    (tmp_path / "cx").mkdir()
    (tmp_path / "cx" / "auth.json").write_text("{}")
    assert agentlogin.codex_signed_in()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cl"))
    (tmp_path / "cl").mkdir()
    (tmp_path / "cl" / ".claude.json").write_text(json.dumps({"oauthAccount": {"x": 1}}))
    assert agentlogin.claude_login()["state"] == "ok"

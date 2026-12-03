"""Claude's sign-in in a hidden terminal and the desktop Setup page (agentlogin, web; Phase 3.3). The `claude` program
is a fake: nothing mints a real token."""
import json
import os
import sys
import time

import pytest

from autoapply import agentbins, agentlogin, classify, config
from test_setup import fresh  # noqa: F401  (the fixture)

TOKEN = "sk-ant-oat01-" + "b" * 60


# ---------- Claude's setup-token in a hidden terminal ----------

def _fake_claude(tmp_path, body: str) -> str:
    f = tmp_path / "claude"
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(0o755)
    return str(f)


def _wait(cond, secs=10):
    end = time.time() + secs
    while time.time() < end:
        st = agentlogin.claude_setup_state()
        if cond(st):
            return st
        time.sleep(0.05)
    return agentlogin.claude_setup_state()


@pytest.mark.skipif(os.name != "posix", reason="pty")
def test_setup_token_in_a_hidden_terminal_saves_the_token_and_never_shows_it(tmp_path):
    exe = _fake_claude(tmp_path, '[ -t 1 ] || { echo "not a terminal"; exit 3; }\n'
                                 "printf 'Opening \\033[4mhttps://claude.ai/oauth/authorize?code=true&x=1\\033[0m\\r\\n'\n"
                                 "sleep 0.3\nprintf '\\342\\234\\273 Done\\r\\n\\r\\n  " + TOKEN + "\\r\\n\\r\\nStore it safely\\r\\n'\n")
    got = []
    agentlogin.start_claude_setup(lambda tok: got.append(tok) or "Claude is signed in.", exe=exe)
    st = _wait(lambda s: not s["running"] and s["exit"] is not None)
    assert got == [TOKEN] and st["exit"] == 0
    assert st["url"] == "https://claude.ai/oauth/authorize?code=true&x=1"
    assert st["done"] and st["message"] == "Claude is signed in."
    assert TOKEN not in json.dumps(st)


@pytest.mark.skipif(os.name != "posix", reason="pty")
def test_a_code_from_another_device_is_typed_into_the_terminal(tmp_path):
    exe = _fake_claude(tmp_path, "printf 'Paste code here if prompted > '\nread code\n"
                                 "[ \"$code\" = 'abc#DEF-1' ] && printf '" + TOKEN + "\\r\\n' || echo wrong\n")
    got = []
    agentlogin.start_claude_setup(lambda tok: got.append(tok) or "ok", exe=exe)
    _wait(lambda s: "Paste code" in " ".join(s["lines"]))
    assert not agentlogin.claude_setup_code("bad code; rm -rf /")
    assert agentlogin.claude_setup_code(" abc#DEF-1 ")
    _wait(lambda s: s["exit"] is not None)
    assert got == [TOKEN]


@pytest.mark.skipif(os.name != "posix", reason="pty")
def test_cancel_stops_it(tmp_path):
    exe = _fake_claude(tmp_path, "printf 'https://claude.ai/x\\r\\n'\nsleep 30\n")
    agentlogin.start_claude_setup(lambda tok: "x", exe=exe)
    assert _wait(lambda s: s["url"])["running"]
    agentlogin.cancel_claude_setup()
    st = _wait(lambda s: not s["running"])
    assert not st["running"] and not st["done"]


# ---------- the dashboard ----------

def test_desktop_routes_are_off_on_a_server(fresh, monkeypatch):  # noqa: F811
    _, c = fresh
    monkeypatch.delenv("AUTOAPPLY_DESKTOP", raising=False)
    assert c.post("/setup/claude-signin").status_code == 404
    assert c.get("/setup/agent-get?name=claude").status_code == 404
    assert "Get Claude Code" not in c.get("/setup").text


def test_desktop_setup_offers_the_download_then_the_sign_in(fresh, monkeypatch, tmp_path):  # noqa: F811
    _, c = fresh
    monkeypatch.setenv("AUTOAPPLY_DESKTOP", "1")
    monkeypatch.setattr(agentbins, "platform_key", lambda *a: "darwin-arm64")
    from autoapply import prefs
    monkeypatch.setattr(prefs, "find_cli", lambda name: None)
    page = c.get("/setup").text
    assert "Get Claude Code" in page and "Get Codex" in page
    monkeypatch.setattr(prefs, "find_cli", lambda name: "/x/claude" if name == "claude" else None)
    monkeypatch.setattr(agentlogin, "find_cli", lambda name: "/x/claude" if name == "claude" else None)
    page = c.get("/setup").text
    assert "Sign in with Claude" in page and "Or paste a token" in page and "docker compose run --rm web claude" not in page
    assert c.post("/setup/agent-get", data={"name": "rm"}).status_code == 404


@pytest.mark.skipif(os.name != "posix", reason="a sh fake claude (Windows: test_setup_token_under_conpty)")
def test_a_token_from_the_terminal_is_checked_like_a_pasted_one(fresh, monkeypatch, tmp_path):  # noqa: F811
    s, c = fresh
    monkeypatch.setenv("AUTOAPPLY_DESKTOP", "1")
    monkeypatch.delenv(agentlogin.TOKEN_KEY, raising=False)
    config.FROM_SECRETS.discard(agentlogin.TOKEN_KEY)
    monkeypatch.setattr(classify, "test_source", lambda name, pr: {"ok": True, "kind": "interview"})
    exe = _fake_claude(tmp_path, "printf '" + TOKEN + "\\r\\n'\n")
    monkeypatch.setattr(agentlogin, "find_cli", lambda name: exe)
    r = c.post("/setup/claude-signin")
    assert r.status_code == 200 and TOKEN not in r.text
    st = _wait(lambda st: st["message"])
    assert st["message"] == "Claude is signed in. Every run uses your subscription."
    assert json.loads((s.data_dir / "secrets.json").read_text())[agentlogin.TOKEN_KEY] == TOKEN
    assert TOKEN not in c.get("/setup/claude-signin").text


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="ConPTY")
def test_setup_token_under_conpty(tmp_path):
    """Windows: the same flow through pywinpty, with a fake claude written in Python."""
    pytest.importorskip("winpty")
    fake = tmp_path / "fake_claude.py"
    fake.write_text("import sys, time\n"
                    "print('Opening https://claude.ai/oauth/authorize?code=true', flush=True)\n"
                    "time.sleep(0.5)\n"
                    f"print('{TOKEN}', flush=True)\n"
                    "print('Store it safely', flush=True)\n")
    got = []
    agentlogin.start_claude_setup(lambda tok: got.append(tok) or "ok", exe=[sys.executable, str(fake)])
    st = _wait(lambda s: s["exit"] is not None, secs=30)
    assert got == [TOKEN] and st["url"].startswith("https://claude.ai/oauth/authorize")
    assert TOKEN not in json.dumps(st)

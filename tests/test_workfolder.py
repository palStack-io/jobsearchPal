"""The desktop app's work folder (autoapply/workfolder.py): where it is, the agent rules kept in step, the shim, and
the Documents links. Paths with a space and an umlaut, as on the spike Mac."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from autoapply import app, daily, workfolder as wf

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "Application Support" / "jöbsearchPal"
    app.ensure_root(r)
    return r


# ---------- where ----------

def test_app_home_per_system(tmp_path):
    assert wf.app_home("darwin", {}, tmp_path) == tmp_path / "Library" / "Application Support" / "jobsearchPal"
    assert wf.app_home("win32", {"LOCALAPPDATA": str(tmp_path / "L")}, tmp_path) == tmp_path / "L" / "jobsearchPal"
    assert wf.app_home("win32", {}, tmp_path) == tmp_path / "AppData" / "Local" / "jobsearchPal"
    assert wf.app_home("linux", {}, tmp_path) == tmp_path / ".local" / "share" / "jobsearchPal"


def test_default_root_is_the_app_data_place(monkeypatch, tmp_path):
    monkeypatch.delenv("AUTOAPPLY_APP_ROOT", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert app.default_root() == wf.app_home()


def test_a_whole_install_in_documents_stays_there(monkeypatch, tmp_path):
    monkeypatch.delenv("AUTOAPPLY_APP_ROOT", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "Documents" / "jobsearchPal").mkdir(parents=True)
    (tmp_path / "Documents" / "jobsearchPal" / "config.yaml").write_text("{}")
    assert app.default_root() == tmp_path / "Documents" / "jobsearchPal"


# ---------- the agent rules ----------

def test_sync_copies_the_rules_without_python3_or_soffice(root):
    changed = wf.sync(root, REPO)
    assert "CLAUDE.md" in changed and "AGENTS.md" in changed and "prompts/stages/apply.md" in changed
    assert (root / "prompts" / "stages" / "apply.md").read_bytes() == (REPO / "prompts" / "stages" / "apply.md").read_bytes()
    allow = json.loads((root / ".claude" / "settings.json").read_text())["permissions"]["allow"]
    assert allow and not [a for a in allow if "python3" in a or "soffice" in a]
    assert "Bash(autoapply fill:*)" in allow
    deny = json.loads((root / ".claude" / "settings.json").read_text())["permissions"]["deny"]
    assert "Read(data/browser-profile/**)" in deny  # the deny list is kept whole
    assert wf.sync(root, REPO) == []  # nothing new: nothing written


def test_sync_never_touches_the_persons_files(root):
    (root / "CLAUDE.local.md").write_text("mine")
    (root / "materials" / "resume.docx").write_bytes(b"x")
    (root / "config.yaml").write_text("mine: 1\n")
    wf.sync(root, REPO)
    assert (root / "CLAUDE.local.md").read_text() == "mine"
    assert (root / "materials" / "resume.docx").read_bytes() == b"x"
    assert (root / "config.yaml").read_text() == "mine: 1\n"


def test_an_update_restores_edited_rules_and_drops_retired_ones(root, tmp_path):
    src = tmp_path / "v1"
    (src / "prompts" / "stages").mkdir(parents=True)
    (src / "prompts" / "stages" / "old.md").write_text("old")
    (src / "prompts" / "stages" / "apply.md").write_text("v1")
    (src / "CLAUDE.md").write_text("rules")
    wf.sync(root, src)
    (root / "prompts" / "stages" / "apply.md").write_text("edited by an agent")
    (root / "prompts" / "mine.md").write_text("the person's own")  # never shipped: never removed
    (src / "prompts" / "stages" / "old.md").unlink()
    (src / "prompts" / "stages" / "apply.md").write_text("v2")
    changed = wf.sync(root, src)
    assert set(changed) == {"prompts/stages/apply.md", "prompts/stages/old.md"}
    assert (root / "prompts" / "stages" / "apply.md").read_text() == "v2"
    assert not (root / "prompts" / "stages" / "old.md").exists()
    assert (root / "prompts" / "mine.md").read_text() == "the person's own"


def test_a_checkout_is_never_synced_onto_itself():
    assert wf.sync(REPO, REPO) == []


# ---------- the shim ----------

@pytest.mark.skipif(sys.platform.startswith("win"), reason="the sh shim")
def test_shim_runs_autoapply_with_this_folders_config(root):
    wf.write_shims(root, daily.self_command(), platform="darwin")
    shim = root / "bin" / "autoapply"
    assert os.access(shim, os.X_OK)
    r = subprocess.run([str(shim), "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "usage" in r.stdout.lower()
    assert f"'{root / 'config.yaml'}'" in shim.read_text()
    git = root / "bin" / "git"
    assert subprocess.run([str(git), "rev-parse"]).returncode == 1  # the quiet stub, never the dialog


def test_windows_shim_and_no_git_stub(root):
    wf.write_shims(root, [r"C:\Program Files\jobsearchPal\jobsearchPal.exe"], platform="win32")
    text = (root / "bin" / "autoapply.cmd").read_text()
    assert text.startswith("@echo off") and r'"C:\Program Files\jobsearchPal\jobsearchPal.exe"' in text
    assert "%*" in text and not (root / "bin" / "git").exists()


def test_the_morning_run_puts_the_shim_first(root):
    wf.write_shims(root, daily.self_command())
    r = daily.Run(root, env={"PATH": "/usr/bin", "HOME": str(root)})
    assert r.env["PATH"].split(os.pathsep)[0] == str(root / "bin")
    assert daily.Run(root.parent, env={"PATH": "/usr/bin", "HOME": str(root)}).env["PATH"].split(os.pathsep)[0] != str(root.parent / "bin")


# ---------- Documents/jobsearchPal ----------

@pytest.mark.skipif(sys.platform.startswith("win"), reason="symlinks; Windows uses junctions")
def test_documents_folder_links_to_the_persons_files(root, tmp_path):
    docs = tmp_path / "Documents" / "jobsearchPal"
    assert wf.link_documents(root, docs) == docs
    (docs / "Your files" / "resume.docx").write_bytes(b"r")  # dropped in through the link
    assert (root / "materials" / "resume.docx").read_bytes() == b"r"
    assert (docs / "Applications").resolve() == (root / "data" / "applications").resolve()
    assert (docs / "About this folder.txt").read_text().startswith("This folder")
    assert wf.link_documents(root, docs) == docs  # again: nothing changes


@pytest.mark.skipif(sys.platform.startswith("win"), reason="symlinks")
def test_links_follow_a_moved_work_folder_but_never_replace_the_persons_folder(root, tmp_path):
    docs = tmp_path / "Documents" / "jobsearchPal"
    wf.link_documents(root, docs)
    (docs / "Applications").unlink()
    (docs / "Applications").mkdir()
    (docs / "Applications" / "mine.txt").write_text("keep")
    other = tmp_path / "elsewhere"
    app.ensure_root(other)
    wf.link_documents(other, docs)
    assert (docs / "Your files").resolve() == (other / "materials").resolve()  # repointed
    assert (docs / "Applications" / "mine.txt").read_text() == "keep"  # a real folder: left alone


def test_open_your_folder_opens_documents(root, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: opened.append(cmd[-1]))
    monkeypatch.setattr(sys, "platform", "darwin")
    app.Launcher(root, 0, folder=tmp_path / "Documents" / "jobsearchPal").open_folder()
    app.Launcher(root, 0).open_folder()
    assert opened == [str(tmp_path / "Documents" / "jobsearchPal"), str(root / "materials")]


# ---------- Windows: junctions and the .cmd shim (run on the desktop-windows CI job) ----------

@pytest.mark.skipif(not sys.platform.startswith("win"), reason="junctions")
def test_windows_documents_folder_uses_junctions(root, tmp_path):
    docs = tmp_path / "Documents" / "jobsearchPal"
    assert wf.link_documents(root, docs) == docs
    assert os.path.isjunction(docs / "Your files") and os.path.isjunction(docs / "Applications")
    (docs / "Your files" / "resume.docx").write_bytes(b"r")
    assert (root / "materials" / "resume.docx").read_bytes() == b"r"
    assert wf.link_documents(root, docs) == docs


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="the .cmd shim")
def test_windows_shim_runs_autoapply(root):
    wf.write_shims(root, daily.self_command())
    r = subprocess.run([str(root / "bin" / "autoapply.cmd"), "--help"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "usage" in r.stdout.lower(), r.stderr[-500:]


def test_a_named_work_folder_leaves_documents_alone(root, tmp_path, monkeypatch):
    """2026-12-02: a run with AUTOAPPLY_APP_ROOT repointed the real Documents/jobsearchPal links at a scratch folder."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("AUTOAPPLY_APP_ROOT", str(root))
    assert wf.prepare(root, daily.self_command()) is None
    assert not (tmp_path / "Documents" / "jobsearchPal").exists()
    monkeypatch.delenv("AUTOAPPLY_APP_ROOT")
    assert wf.prepare(root, daily.self_command()) == tmp_path / "Documents" / "jobsearchPal"

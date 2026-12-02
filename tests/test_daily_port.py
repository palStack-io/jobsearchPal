"""The Python morning run (autoapply/daily.py) does exactly what daily.sh did (2026-12-02, desktop app Phase 1).

tests/fixtures/daily-legacy.sh is daily.sh as it was before the port. Each scenario runs it and the Python run against
the same fake `autoapply`, `claude`, `codex`, `flock` and `curl`, then compares every call (arguments, input and the
environment that matters), the day's notes, data/cron.log and the run's own output, timestamps aside.
Delete this file and the fixture once the Python run has a month of real mornings behind it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
LEGACY = REPO / "tests" / "fixtures" / "daily-legacy.sh"
ENV_KEYS = ("AUTOAPPLY_PREP_ONLY", "AUTOAPPLY_TRIGGER", "AUTOAPPLY_JOB", "AUTOAPPLY_LEAD", "OPENROUTER_API_KEY")

FAKE_AUTOAPPLY = r'''#!{py}
import json, os, sys
argv = sys.argv[1:]
stdin = sys.stdin.read() if argv[:1] == ["log-daily"] else None
sc = json.load(open(os.environ["FAKE_SCENARIO"]))
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"prog": "autoapply", "argv": argv, "stdin": stdin,
                        "env": {k: os.environ.get(k) for k in %(keys)r}}) + "\n")
joined = " ".join(argv)
key = max((k for k in sc["aa"] if joined == k or joined.startswith(k + " ")), key=len, default=None)
r = sc["aa"].get(key, {})
sys.stdout.write(r.get("out", "")); sys.stderr.write(r.get("err", ""))
sys.exit(r.get("rc", 0))
'''

FAKE_AGENT = r'''#!{py}
import json, os, sys
name = os.path.basename(sys.argv[0])
argv = sys.argv[1:]
stdin = sys.stdin.read() if name == "codex" else None
sc = json.load(open(os.environ["FAKE_SCENARIO"]))
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"prog": name, "argv": argv, "stdin": stdin,
                        "env": {k: os.environ.get(k) for k in %(keys)r}}) + "\n")
r = sc.get(name, {})
if name == "codex" and "-o" in argv:
    open(argv[argv.index("-o") + 1], "w").write(r.get("last", ""))
sys.stdout.write(r.get("out", ""))
sys.exit(r.get("rc", 0))
'''

FAKE_CURL = r'''#!{py}
import json, os, sys
a = sys.argv[1:]
h = {x.split(": ", 1)[0]: x.split(": ", 1)[1] for i, x in enumerate(a) if i and a[i - 1] == "-H"}
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"prog": "ntfy", "topic": a[-1].rsplit("/", 1)[-1], "msg": a[a.index("-d") + 1],
                        "click": h.get("Click", "")}) + "\n")
'''

FAKE_DATE = r'''#!{py}
# GNU date for the formats daily.sh uses (macOS's date has no -Is).
import sys
from datetime import datetime
a = sys.argv[1:]
now = datetime.now().astimezone()
if a == ["-Is"]:
    print(now.isoformat(timespec="seconds"))
else:
    print(now.strftime(a[0][1:].replace("%F", "%Y-%m-%d")))
'''

DRIVER = r'''
import json, os, sys
from pathlib import Path
from autoapply import daily
def post(topic, msg, click):
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(json.dumps({"prog": "ntfy", "topic": topic, "msg": msg, "click": click}) + "\n")
sys.exit(daily.Run(Path.cwd(), me=[sys.argv[1]], post=post).main())
'''


def _bash() -> str | None:
    for b in ("/opt/homebrew/bin/bash", "/usr/local/bin/bash", shutil.which("bash")):
        if b and Path(b).exists():
            v = subprocess.run([b, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True).stdout.strip()
            return b if v.isdigit() else None
    return None


def _major(b):
    return int(subprocess.run([b, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True).stdout.strip())


def _world(tmp: Path, name: str, scenario: dict):
    root, bin_ = tmp / name / "root", tmp / name / "bin"
    (root / "scripts").mkdir(parents=True)
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.json").write_text("{}")
    bin_.mkdir()
    shutil.copy(LEGACY, root / "scripts" / "daily.sh")
    keys = ENV_KEYS
    files = {"autoapply": FAKE_AUTOAPPLY, "claude": FAKE_AGENT, "codex": FAKE_AGENT, "curl": FAKE_CURL, "date": FAKE_DATE}
    for n, body in files.items():
        if n in scenario.get("missing", []):
            continue
        (bin_ / n).write_text(body.replace("{py}", sys.executable) % {"keys": keys} if "%(keys)" in body
                              else body.replace("{py}", sys.executable))
    (bin_ / "flock").write_text("#!/bin/sh\nexit 0\n")
    for f in bin_.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    sc = tmp / name / "scenario.json"
    sc.write_text(json.dumps(scenario))
    log = tmp / name / "calls.jsonl"
    env = {"PATH": f"{bin_}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(tmp / name / "home"),
           "FAKE_SCENARIO": str(sc), "FAKE_LOG": str(log), "AUTOAPPLY_AGENT_ENV": "1", "TZ": "UTC", "LANG": "C",
           "PYTHONPATH": str(REPO), **scenario.get("env", {})}
    return root, bin_, log, env


STAMP = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d)?([+-]\d\d:\d\d|Z)?")


def _norm(text: str) -> str:
    return STAMP.sub("<when>", text)


def _result(root: Path, log: Path, proc) -> dict:
    daily = root / "data" / "daily"
    notes = {p.name.replace(p.stem, "<day>"): _norm(p.read_text()) for p in daily.glob("*.md")} if daily.exists() else {}
    calls = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    for c in calls:
        if c.get("argv") and c["argv"][:1] == ["-p"]:
            c["argv"] = c["argv"][:1] + [_norm(c["argv"][1])] + [a if not a.endswith("settings.json") else "<settings>" for a in c["argv"][2:]]
        if c.get("argv"):
            c["argv"] = [_norm(a) for a in c["argv"]]
    cron = root / "data" / "cron.log"
    return {"calls": calls, "notes": notes, "cron": _norm(cron.read_text()) if cron.exists() else "",
            "out": _norm(proc.stdout), "rc": proc.returncode, "running_left": (daily / ".running").exists()}


def _both(tmp: Path, scenario: dict) -> tuple[dict, dict]:
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    if scenario.get("bash4") and _major(bash) < 4:
        pytest.skip("this daily.sh path needs bash 4+ (an empty array under set -u); macOS has 3.2")
    root, _, log, env = _world(tmp, "sh", scenario)
    sh = subprocess.run([bash, str(root / "scripts" / "daily.sh")], cwd=root, env=env, capture_output=True, text=True,
                        timeout=120)
    old = _result(root, log, sh)
    root, bin_, log, env = _world(tmp, "py", scenario)
    py = subprocess.run([sys.executable, "-c", DRIVER, str(bin_ / "autoapply")], cwd=root, env=env,
                        capture_output=True, text=True, timeout=120)
    assert py.returncode == 0 or not py.stderr, py.stderr
    return old, _result(root, log, py)


BASE = {
    "setup-check": {"out": "ready\n"},
    "daily-stages": {"out": "rank prep\n"},
    "coach": {"rc": 2},
    "quick-pick": {"rc": 2},
    "daily-agent": {"out": "claude sonnet subscription\n"},
    "daily-prompt": {"out": "Do the stage.\n"},
    "log-daily": {"out": "stage summary\n"},
    "daily-picks": {"out": "gh:a:1 gh:b:2\n"},
    "apply-once gh:b:2": {"out": "Beta: ready to review\n"},
    "apply-once": {"rc": 2},
    "resume-rebuild": {"out": "rebuilt the base resume\n"},
    "drafts-once": {"out": "2 drafts\n", "err": "drafts said this on stderr\n"},
    "brief --send": {"out": "sent: Job search brief\n"},
    "leads lookup": {"out": "0\n"},
    "sync-email": {"rc": 1},
}

SCENARIOS = {
    "cron, coach off, quick pick off, the agent ranks, one apply in one call": {"aa": BASE},
    "manual run now, the coach picks": {"aa": {**BASE, "coach": {"out": "3 picks\n"}}, "env": {"AUTOAPPLY_TRIGGER": "manual"}},
    "setup not finished": {"aa": {**BASE, "setup-check": {"rc": 1, "err": "setup not finished: contact details\n"}}},
    "the run is blocked by the budget": {"aa": {**BASE, "daily-agent": {"out": "claude - blocked\n", "err": "x\nover budget\n"}}},
    "the agent isn't installed": {"aa": {**BASE, "daily-agent": {"out": "claude - subscription\n"}}, "missing": ["claude"]},
    "a stage fails": {"aa": BASE, "claude": {"rc": 1}},
    "coach fails, quick pick looks up alerts and picks": {"aa": {**BASE, "coach": {"rc": 1, "out": "half\n"},
                                                               "quick-pick --alerts": {"out": "2\n"},
                                                               "quick-pick": {"out": "picked 2\n"}}},
    "coach fails, quick pick fails": {"aa": {**BASE, "coach": {"rc": 1}, "quick-pick": {"rc": 1}}},
    "starred leads are looked up first": {"aa": {**BASE, "leads lookup": {"out": "2\n"}}},
    "auto apply on a lead found on the company site": {
        "aa": {**BASE, "leads job": {"out": "gh:lead:9\n"}, "leads note": {"out": "noted\n"}},
        "env": {"AUTOAPPLY_LEAD": "acme|ae", "AUTOAPPLY_TRIGGER": "manual"}},
    "prep only on a lead found on the company site": {
        "aa": {**BASE, "leads job": {"out": "gh:lead:9\n"}},
        "env": {"AUTOAPPLY_LEAD": "acme|ae", "AUTOAPPLY_PREP_ONLY": "1", "AUTOAPPLY_TRIGGER": "manual"}},
    "a lead only pasted: prepped from the paste": {
        "aa": {**BASE, "leads job": {"out": ""}, "leads from-paste": {"out": "manual:p1\n"}},
        "env": {"AUTOAPPLY_LEAD": "acme|ae", "AUTOAPPLY_TRIGGER": "manual"}},
    "a lead not found anywhere": {
        "aa": {**BASE, "leads job": {"rc": 1}, "leads from-paste": {"rc": 1}, "leads lookup": {"out": "1\n"}},
        "env": {"AUTOAPPLY_LEAD": "acme|ae", "AUTOAPPLY_TRIGGER": "manual"}},
    "prepare one job": {"aa": BASE, "env": {"AUTOAPPLY_JOB": "gh:a:1", "AUTOAPPLY_TRIGGER": "manual"}},
    "prep only one job": {"aa": BASE, "env": {"AUTOAPPLY_JOB": "gh:a:1", "AUTOAPPLY_PREP_ONLY": "1", "AUTOAPPLY_TRIGGER": "manual"}},
    "rewrite a letter, the refill fails": {"aa": {**BASE, "refill": {"rc": 1, "err": "refill broke\n"}},
                                           "env": {"AUTOAPPLY_JOB": "gh:a:1", "AUTOAPPLY_LETTER": "shorter",
                                                   "AUTOAPPLY_TRIGGER": "manual"}},
    "drafts in one call fail, the agent drafts": {"aa": {**BASE, "drafts-once": {"rc": 1}}},
    "brief email fails": {"aa": {**BASE, "brief --send": {"rc": 1, "out": "smtp said no\n"}}},
    "phone push with a pal line and a to-do": {
        "aa": {**BASE, "coach-paused": {"rc": 1}, "todo-line": {"out": "3 to do\n"}, "pal-line": {"out": "Nice week\n"}},
        "env": {"NTFY_TOPIC": "jsp-test", "REVIEW_URL": "http://review"}},
    "phone push while the coach is paused": {"aa": {**BASE, "coach-paused": {"rc": 0}}, "env": {"NTFY_TOPIC": "jsp-test"}},
    "codex on OpenRouter": {
        "bash4": True,
        "aa": {**BASE, "daily-agent": {"out": "codex gpt-x openrouter\n"},
               "daily-env": {"out": "export OPENROUTER_API_KEY='sk-or-test'\n"}},
        "codex": {"last": "codex said done\n"}},
    "codex with no last message": {"bash4": True, "aa": {**BASE, "daily-agent": {"out": "codex - subscription\n"}},
                                   "codex": {"rc": 1, "last": ""}},
}


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_python_run_matches_daily_sh(tmp_path, name):
    old, new = _both(tmp_path, SCENARIOS[name])
    assert new["calls"] == old["calls"]
    assert new["notes"] == old["notes"]
    assert new["cron"] == old["cron"]
    assert new["out"] == old["out"]
    assert new["rc"] == old["rc"] and not new["running_left"] and not old["running_left"]

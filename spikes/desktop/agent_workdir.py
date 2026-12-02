"""Spike (a): a work folder the way the app would lay it out, for one `apply` stage with only the vendor CLI and an
`autoapply` shim on PATH (throwaway; see README.md).

Run: python agent_workdir.py WORK_DIR PYTHON REPO_ROOT FORM_URL [SOFFICE_DIR]
Prints the job id. WORK_DIR/bin holds the shim and tripwires for python3 and git (on a clean Mac either one opens
the developer-tools dialog), which log any call to WORK_DIR/tripwire.log and fail.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import docx

work, py, repo, form_url = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
soffice_dir = sys.argv[5] if len(sys.argv) > 5 else ""
work.mkdir(parents=True, exist_ok=True)

# The agent rules, prompts and permission list (what the app copies on install and update).
for f in ("AGENTS.md", "CLAUDE.md"):
    shutil.copy(repo / f, work / f)
shutil.copytree(repo / "prompts", work / "prompts", dirs_exist_ok=True)
settings = json.loads((repo / ".claude/settings.json").read_text())
settings["permissions"]["allow"] = [a for a in settings["permissions"]["allow"]
                                    if not a.startswith(("Bash(python3", "Bash(soffice"))]
(work / ".claude").mkdir(exist_ok=True)
(work / ".claude/settings.json").write_text(json.dumps(settings, indent=2))

# The person's side: config, profile, a base resume, a few facts.
(work / "config.yaml").write_text("data_dir: ./data\nboards: []\nfeeds: []\nsearch:\n  title_keywords: [analytics engineer]\n"
                                  "review: {host: 127.0.0.1, port: 8799}\nbrowser: {headless: true}\n")
shutil.copy(repo / "profile.example.yaml", work / "profile.yaml")
(work / "CLAUDE.local.md").write_text("# About me\nJane Doe, Springfield IL. US citizen, no sponsorship needed. "
                                      "Pay ask: $150,000. Files: `Doe Resume - <Company>.pdf`.\n")
m = work / "materials"
(m / "context").mkdir(parents=True, exist_ok=True)
(m / "context/facts.md").write_text("- Rebuilt the dbt project at Example Corp: model build time from 4 hours to 35 minutes.\n"
                                    "- Led a team of 3 analytics engineers; 40 dashboards moved to the semantic layer.\n")
d = docx.Document()
for text, bold, style in [("Jane Doe", True, None), ("Springfield, IL | jane.doe@example.com", False, None),
                          ("ANALYTICS ENGINEER", True, None), ("Analytics engineer with 8 years in dbt and SQL.", False, None),
                          ("CORE SKILLS", True, None), ("Tools: dbt, Snowflake, Looker, Python", False, None),
                          ("PROFESSIONAL EXPERIENCE", True, None), ("Senior Analytics Engineer | Example Corp\t2020 – Present", True, None),
                          ("Rebuilt the dbt project; model builds from 4 hours to 35 minutes.", False, "List Bullet"),
                          ("Led 3 analytics engineers.", False, "List Bullet"),
                          ("EDUCATION", True, None), ("B.S. Statistics (2016)", False, None)]:
    p = d.add_paragraph(style=style)
    p.add_run(text).bold = bold
d.save(m / "Doe Resume - Base.docx")

# The shim the agents call, and the tripwires.
b = work / "bin"
b.mkdir(exist_ok=True)
env_line = f'export PYTHONPATH="{repo}"\n'
(b / "autoapply").write_text(f'#!/bin/sh\n{env_line}exec "{py}" -m autoapply.cli "$@"\n')
for name in ("python3", "python", "git", "pip3", "pdftotext", "curl"):
    (b / name).write_text(f'#!/bin/sh\necho "$(date +%T) {name} $*" >> "{work}/tripwire.log"\n'
                          f'echo "{name} is not available here" >&2\nexit 1\n')
for f in b.iterdir():
    f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

env = {**os.environ, "PATH": f"{b}:{soffice_dir}:/usr/bin:/bin"}
out = subprocess.run([str(b / "autoapply"), "add", form_url, "--company", "Acme", "--title", "Senior Analytics Engineer"],
                     cwd=work, env=env, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
sys.path.insert(0, str(repo))
from autoapply.db import DB  # noqa: E402
DB(work / "data" / "autoapply.db").update(out, description=(
    "Acme is hiring a Senior Analytics Engineer to own our dbt project on Snowflake, build the semantic layer behind "
    "our Looker dashboards and mentor two analysts. You have 5+ years of SQL and dbt, have cut warehouse costs or "
    "build times before, and explain data to non-technical teams. Remote (US)."))
print(out)

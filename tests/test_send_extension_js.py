"""Send to Pal's connect helpers (extension/connect.js), run in node: the address the person types and the code they
paste, including the old one-line pal1 code, which keeps working."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

RUN = r"""
const fs = require("fs"); const vm = require("vm");
const ctx = { atob: (s) => Buffer.from(s, "base64").toString("binary"), URL };
vm.createContext(ctx); vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const out = {};
for (const [name, args] of JSON.parse(process.argv[2])) {
  try { out[name + ":" + JSON.stringify(args)] = ctx.PalConnect[name](...args); }
  catch (e) { out[name + ":" + JSON.stringify(args)] = "ERR"; }
}
console.log(JSON.stringify(out));
"""


def run(calls):
    node = shutil.which("node")
    if not node:
        if os.environ.get("CI"):
            pytest.fail("node is needed in CI")
        pytest.skip("node not installed")
    r = subprocess.run([node, "-e", RUN, str(ROOT / "extension" / "connect.js"), json.dumps(calls)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    return [got[f"{n}:{json.dumps(a, ensure_ascii=False, separators=(',', ':'))}"] for n, a in calls]


def test_the_address_is_cleaned_to_a_site():
    assert run([["address", ["100.64.12.7:8787"]], ["address", ["  http://100.64.12.7:8787/roles  "]],
                ["address", ["https://pal.example.org/"]], ["address", ["HTTP://127.0.0.1:8787"]]]) == [
        "http://100.64.12.7:8787", "http://100.64.12.7:8787", "https://pal.example.org", "http://127.0.0.1:8787"]


def test_odd_addresses_are_refused():
    assert run([["address", [""]], ["address", ["ftp://host"]], ["address", ["http://"]],
                ["address", ["not an address"]]]) == ["ERR", "ERR", "ERR", "ERR"]


def test_the_code_loses_its_spaces_and_an_old_one_line_code_still_works():
    import base64
    old = "pal1." + base64.urlsafe_b64encode(json.dumps({"url": "http://10.0.0.5:8787/", "key": "abc-_123"}).encode()) \
        .decode().rstrip("=")
    assert run([["code", ["K7f2 9QxM p4L- r_8d"]], ["code", [old]], ["code", ["   "]]]) == [
        {"key": "K7f29QxMp4L-r_8d"}, {"key": "abc-_123", "url": "http://10.0.0.5:8787"}, "ERR"]


def test_a_code_with_stray_characters_is_refused_not_sent():
    """A smart quote or dash pasted with the code would make the browser refuse the request; say so instead."""
    import base64
    blank_key = "pal1." + base64.urlsafe_b64encode(json.dumps({"url": "http://h:1", "key": "  "}).encode()).decode()
    assert run([["code", ["K7f2 9QxM’"]], ["code", ["K7f2—9QxM"]], ["code", [blank_key]],
                ["code", ["abc_-XYZ 019"]]]) == ["ERR", "ERR", "ERR", {"key": "abc_-XYZ019"}]


def test_the_permission_pattern_has_no_port():
    """Firefox refuses a match pattern with a port (Chrome ignores it), so the browser is asked for the host on any port."""
    assert run([["pattern", ["http://127.0.0.1:8787"]], ["pattern", ["https://jobs.example.org"]],
                ["pattern", ["http://[fd7a::1]:8787"]]]) == [
        "http://127.0.0.1/*", "https://jobs.example.org/*", "http://[fd7a::1]/*"]

"""Spike (c), Windows: `claude setup-token` under ConPTY (pywinpty), up to the browser step (throwaway).
Run: python pty_token_win.py CLAUDE_EXE"""
import os, re, sys, time
from winpty import PtyProcess
env = dict(os.environ, BROWSER="cmd /c echo")
p = PtyProcess.spawn([sys.argv[1], "setup-token"], dimensions=(50, 200), env=env)
buf, t0 = "", time.time()
while time.time() - t0 < 60 and p.isalive():
    try:
        buf += p.read(65536)
    except EOFError:
        break
    if "Paste" in buf or "paste" in buf:
        time.sleep(1)
        break
p.terminate(force=True)
text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r", "", buf)
print("SECONDS", round(time.time() - t0, 1))
print("HAS_URL", bool(re.search(r"https://\S+", text)))
print(re.sub(r"(https://[^/\s]+)/\S+", r"\1/...", text)[-3000:])

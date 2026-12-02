"""Spike (c): run `claude setup-token` in a pseudo-terminal, capture what it shows, stop at the browser step."""
import os, pty, re, select, subprocess, sys, time
home, claude = sys.argv[1], sys.argv[2]
noop = os.path.join(home, "nobrowser.sh")
open(noop, "w").write("#!/bin/sh\necho \"BROWSER-CALLED $1\" >> \"$(dirname \"$0\")/browser.log\"\n"); os.chmod(noop, 0o755)
env = {"HOME": home, "PATH": "/usr/bin:/bin", "TERM": "xterm-256color", "BROWSER": noop, "LANG": "en_US.UTF-8"}
m, s = pty.openpty()
os.set_blocking(m, False)
import fcntl, termios, struct
fcntl.ioctl(s, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 200, 0, 0))
p = subprocess.Popen([claude, "setup-token"], stdin=s, stdout=s, stderr=s, env=env, cwd=home, start_new_session=True)
os.close(s)
buf, t0, url = b"", time.time(), None
while time.time() - t0 < 40 and p.poll() is None:
    r, _, _ = select.select([m], [], [], 0.5)
    if r:
        try: buf += os.read(m, 65536)
        except OSError: break
    text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r", "", buf.decode("utf-8", "replace"))
    hit = re.search(r"https://\S+", text.replace("\n", ""))
    if hit and ("Paste" in text or "code" in text.lower()) and time.time() - t0 > 3:
        url = hit.group(0); break
p.terminate(); time.sleep(0.5); p.kill() if p.poll() is None else None
text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r", "", buf.decode("utf-8", "replace"))
print("SECONDS", round(time.time() - t0, 1), "EXIT", p.poll())
import urllib.parse as U; print("URL_FOUND", bool(url), U.urlsplit(url).netloc if url else "", U.parse_qs(U.urlsplit(url).query).get("redirect_uri") if url else "")
print("---- screen (urls cut) ----")
print(re.sub(r"(https://[^/\s]+)/\S+", r"\1/…", text)[-2500:])

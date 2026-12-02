"""Spike (a/c): download a pinned Claude Code binary and check it against the vendor's manifest (throwaway).
Run: python get_claude.py VERSION PLATFORM OUT_FILE   (platform: darwin-arm64, win32-x64, ...)"""
import hashlib, json, sys, urllib.request
base = "https://downloads.claude.ai/claude-code-releases"
ver, plat, out = sys.argv[1:4]
man = json.load(urllib.request.urlopen(f"{base}/{ver}/manifest.json"))
want = man["platforms"][plat]["checksum"]
name = "claude.exe" if plat.startswith("win32") else "claude"
data = urllib.request.urlopen(f"{base}/{ver}/{plat}/{name}").read()
got = hashlib.sha256(data).hexdigest()
assert got == want, (got, want)
open(out, "wb").write(data)
print("OK", ver, plat, len(data) // 1_000_000, "MB", got[:12])

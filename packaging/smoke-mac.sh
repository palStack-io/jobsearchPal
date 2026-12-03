#!/bin/bash
# Checks a built jobsearchPal.app without touching the person's own folders: everything runs with a throwaway HOME
# (so the work folder, the Documents links and the login item all land there) and no browser opens.
#   packaging/smoke-mac.sh [path/to/jobsearchPal.app]
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="${1:-$REPO/build/dist/jobsearchPal.app}"
EXE="$APP/Contents/MacOS/jobsearchPal"
T="$(mktemp -d "${TMPDIR:-/tmp}/jsp smoke ä.XXXXXX")"  # a space and an umlaut, as on the spike Mac
export HOME="$T/home" BROWSER=true
W="$HOME/Library/Application Support/jobsearchPal"
mkdir -p "$W/data"
echo paused > "$W/data/paused"  # no morning run (nor a catch-up) during the check
PORT=18799
cleanup() { [ -n "${PID:-}" ] && kill "$PID" 2>/dev/null; wait 2>/dev/null; rm -rf "$T"; }
trap cleanup EXIT
fail() { echo "FAIL: $*"; [ -f "$T/app.log" ] && tail -20 "$T/app.log"; exit 1; }

echo "== signature"
codesign --verify --deep --strict "$APP" || fail "signature"
codesign -d --entitlements - "$APP/Contents/Frameworks/playwright/driver/node" 2>/dev/null | grep -q allow-jit || fail "node lacks allow-jit"
plutil -extract LSUIElement raw "$APP/Contents/Info.plist" | grep -q true || fail "LSUIElement"

echo "== a step runs"
"$EXE" --help | grep -q "usage" || fail "--help"

echo "== a real browser page through Playwright (hardened runtime)"
mkdir -p "$T/scan"
cp "$REPO/config.example.yaml" "$T/scan/config.yaml"
printf '<form><label>First name <input name="first"></label><label>Email <input type="email" name="email"></label></form>' > "$T/scan/form.html"
(cd "$T/scan" && "$EXE" scan "file://$T/scan/form.html") > "$T/scan.json" 2> "$T/scan.err" || { cat "$T/scan.err"; fail "scan"; }
grep -q '"Email"' "$T/scan.json" || fail "scan found no Email field"

echo "== the app: work folder, shim, dashboard, a second launch"
"$EXE" app --no-tray > "$T/app.log" 2>&1 &
PID=$!
for _ in $(seq 1 60); do grep -q "is running" "$T/app.log" 2>/dev/null && break; sleep 0.5; done
grep -q "is running" "$T/app.log" || fail "the app didn't start"
PORT="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["port"])' "$W/data/app.json")"
for f in CLAUDE.md AGENTS.md prompts/stages/apply.md .claude/settings.json config.example.yaml bin/autoapply bin/git; do
  [ -e "$W/$f" ] || fail "work folder lacks $f"
done
grep -q python3 "$W/.claude/settings.json" && fail "python3 is still allowed"
[ -L "$HOME/Documents/jobsearchPal/Your files" ] || fail "no Documents link"
"$W/bin/autoapply" --help | grep -q usage || fail "the shim"
code="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "http://127.0.0.1:$PORT/login")"
[[ "$code" == "303 http://127.0.0.1:$PORT/account" ]] || fail "dashboard answered $code"
"$EXE" app --no-tray | grep -q "already running" || fail "a second launch didn't hand over"
echo "== the app's own window (WebKit, through pywebview)"
win="$("$EXE" window --root "$W" --url "http://127.0.0.1:$PORT/" --check 2>&1)" || fail "the window: $win"
[[ "$win" == *"links=True"* && "$win" == *"jobsearchPal"* ]] || fail "the window: $win"
echo "$win"
grep -q "/MacOS/" "$W/bin/autoapply" || fail "the shim doesn't call the app"
kill "$PID"; wait "$PID" 2>/dev/null || true; PID=""
echo "OK: $(du -sh "$APP" | cut -f1) app; work folder, shim, dashboard, browser, hand-over and window all work"

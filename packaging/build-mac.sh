#!/bin/bash
# Builds jobsearchPal.app and jobsearchPal-<version>-<arch>.dmg (Phase 3.4). Run from anywhere on a Mac:
#   packaging/build-mac.sh
# Signing:
#   - default: ad-hoc, hardened runtime. For testing on this Mac and in CI; Gatekeeper warns on other Macs.
#   - SIGN_IDENTITY="Developer ID Application: <name> (<team>)": the real signature, with a secure timestamp.
#   - plus NOTARY_PROFILE=<keychain profile from `xcrun notarytool store-credentials`>: notarize and staple the .dmg.
# Output in build/: jobsearchPal.app, the .dmg and its .sha256.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
PY="${PYTHON:-python3.12}"
# One source with the Docker image (Dockerfile pins the same Playwright); PyInstaller and rumps pinned here.
PLAYWRIGHT_VERSION="1.49.1"
PYINSTALLER_VERSION="6.22.3"
PYWEBVIEW_VERSION="6.2.1"
RUMPS_VERSION="0.4.0"
VERSION="$("$PY" -c 'import tomllib;print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
ARCH="$(uname -m)"
OUT="$REPO/build"
VENV="$OUT/venv-mac"
mkdir -p "$OUT"

echo "== tools ($PY, Playwright $PLAYWRIGHT_VERSION, PyInstaller $PYINSTALLER_VERSION)"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q "pyinstaller==$PYINSTALLER_VERSION" "playwright==$PLAYWRIGHT_VERSION" "rumps==$RUMPS_VERSION" "pywebview==$PYWEBVIEW_VERSION"
"$VENV/bin/pip" install -q .  # not editable: the build must not depend on this checkout's path

echo "== icon"
SET="$OUT/jobsearchPal.iconset"
rm -rf "$SET" && mkdir -p "$SET"
for s in 16 32 128 256 512; do
  sips -z $s $s packaging/icon-512.png --out "$SET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2)); [ $d -le 512 ] && sips -z $d $d packaging/icon-512.png --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$SET" -o "$OUT/jobsearchPal.icns"

echo "== freeze"
rm -rf "$OUT/dist" "$OUT/work"
"$VENV/bin/pyinstaller" -y --log-level WARN --distpath "$OUT/dist" --workpath "$OUT/work" packaging/jobsearchPal.spec
APP="$OUT/dist/jobsearchPal.app"

echo "== sign"
IDENTITY="${SIGN_IDENTITY:--}"
APP_ENT="packaging/entitlements.plist"
NODE_ENT="packaging/entitlements-node.plist"
if [ "$IDENTITY" = "-" ]; then
  # Ad-hoc signatures have no Team ID, so the hardened runtime refuses to load the bundle's own libraries without this.
  # The Developer ID build shouldn't need it (one Team ID for every file): check at notarization (spike b).
  APP_ENT="$OUT/entitlements-adhoc.plist"
  cp packaging/entitlements.plist "$APP_ENT"
  /usr/libexec/PlistBuddy -c "Add :com.apple.security.cs.disable-library-validation bool true" "$APP_ENT"
  TS=(--timestamp=none)
else
  TS=(--timestamp)
fi
# Inside out: every Mach-O file, then the bundle (signing the bundle re-signs its main program, so the main
# entitlements go on the bundle signature). Playwright's node needs allow-jit under the hardened runtime.
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    ent=()
    [ "$(basename "$f")" = "node" ] && ent=(--entitlements "$NODE_ENT")
    codesign --force --options runtime "${TS[@]}" ${ent[@]+"${ent[@]}"} --sign "$IDENTITY" "$f"
  fi
done < <(find "$APP/Contents" -type f \( -perm -u+x -o -name "*.dylib" -o -name "*.so" \) -not -path "*/MacOS/jobsearchPal" -print0)
codesign --force --options runtime "${TS[@]}" --entitlements "$APP_ENT" --sign "$IDENTITY" "$APP"
codesign --verify --deep --strict "$APP"

echo "== dmg"
DMG="$OUT/jobsearchPal-$VERSION-$ARCH.dmg"
STAGE="$OUT/dmg"
rm -rf "$STAGE" "$DMG" && mkdir -p "$STAGE"
ditto "$APP" "$STAGE/jobsearchPal.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -quiet -volname "jobsearchPal" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG"
rm -rf "$STAGE"
if [ "$IDENTITY" != "-" ]; then
  codesign --force "${TS[@]}" --sign "$IDENTITY" "$DMG"
  if [ -n "${NOTARY_PROFILE:-}" ]; then
    echo "== notarize"
    xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  fi
fi
(cd "$OUT" && shasum -a 256 "$(basename "$DMG")" > "$(basename "$DMG").sha256")

echo "== done"
du -sh "$APP" "$DMG"
echo "$DMG"

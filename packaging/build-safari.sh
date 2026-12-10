#!/bin/bash
# Builds "Send to Pal.app", the Safari version of the Send to Pal extension, from extension/ (2026-12-10).
# Safari extensions ship inside a Mac app: Apple's converter wraps extension/ in a small Xcode project, which this
# script makes fresh each time (nothing generated is kept in the repo), then builds. Run on a Mac with Xcode:
#   packaging/build-safari.sh
# A new build number each time, so Safari takes the new extension over one it has cached.
# Signing as build-mac.sh: ad-hoc by default (this Mac only, with Safari's "Allow unsigned extensions"), or
#   SIGN_IDENTITY="Developer ID Application" DEVELOPMENT_TEAM=<team> [NOTARY_PROFILE=<keychain profile>]
# Output in build/: "Send to Pal.app" and send-to-pal-safari.zip (the app, zipped for a release).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/build/safari"
VERSION="$(python3 -c 'import json;print(json.load(open("'"$REPO"'/extension/manifest.json"))["version"])')"
if [ -n "${NOTARY_PROFILE:-}" ] && [ -z "${SIGN_IDENTITY:-}" ]; then
  echo "NOTARY_PROFILE needs SIGN_IDENTITY: Apple notarizes only Developer ID signed apps" >&2; exit 1
fi
rm -rf "$OUT" && mkdir -p "$OUT"

echo "== convert extension/ (Send to Pal $VERSION)"
xcrun safari-web-extension-converter "$REPO/extension" --project-location "$OUT/proj" --app-name "Send to Pal" \
  --bundle-identifier io.palstack.sendtopal --macos-only --copy-resources --no-open --no-prompt --force >/dev/null

# The converter's defaults that don't fit: the app's id must prefix the extension's (io.palstack.sendtopal.Extension),
# and it targets the building Mac's macOS. Safari's Manifest V3 needs macOS 12 or later.
PROJ="$OUT/proj/Send to Pal/Send to Pal.xcodeproj"
python3 - "$PROJ" <<'EOF'
import pathlib, re, sys
proj = pathlib.Path(sys.argv[1])
f = next(p for p in proj.iterdir() if p.suffix in (".pbxproj", ".xcproj"))
s = f.read_text()
s = re.sub(r'"?PRODUCT_BUNDLE_IDENTIFIER"?\s*[:=]\s*"?io\.palstack\.Send-to-Pal"?',
           lambda m: m.group(0).replace("io.palstack.Send-to-Pal", "io.palstack.sendtopal"), s)
s = re.sub(r'("?MACOSX_DEPLOYMENT_TARGET"?\s*[:=]\s*"?)\d+(\.\d+)?', r'\g<1>12.0', s)
s = s.replace('"INFOPLIST_KEY_NSHumanReadableCopyright": ""',
              '"INFOPLIST_KEY_NSHumanReadableCopyright": "Part of jobsearchPal, from palStack Labs. AGPL-3.0."')
f.write_text(s)
if "io.palstack.Send-to-Pal" in s:
    sys.exit("the app's bundle id was not fixed: the converter's project format changed")
EOF

echo "== build"
SIGN=(CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual)
if [ -n "${SIGN_IDENTITY:-}" ]; then
  SIGN=(CODE_SIGN_STYLE=Manual "CODE_SIGN_IDENTITY=$SIGN_IDENTITY" "DEVELOPMENT_TEAM=${DEVELOPMENT_TEAM:?set DEVELOPMENT_TEAM}"
        OTHER_CODE_SIGN_FLAGS=--timestamp)
fi
xcodebuild -project "$PROJ" -scheme "Send to Pal" -configuration Release -derivedDataPath "$OUT/dd" \
  -archivePath "$OUT/SendToPal.xcarchive" archive ENABLE_HARDENED_RUNTIME=YES \
  "MARKETING_VERSION=$VERSION" "CURRENT_PROJECT_VERSION=$(date -u +%Y%m%d%H%M)" "${SIGN[@]}" > "$OUT/build.log" 2>&1 \
  || { tail -30 "$OUT/build.log"; exit 1; }
cp -R "$OUT/SendToPal.xcarchive/Products/Applications/Send to Pal.app" "$OUT/"
codesign --verify --deep --strict "$OUT/Send to Pal.app"

if [ -n "${NOTARY_PROFILE:-}" ]; then
  echo "== notarize"
  (cd "$OUT" && ditto -c -k --keepParent "Send to Pal.app" notarize.zip \
    && xcrun notarytool submit notarize.zip --keychain-profile "$NOTARY_PROFILE" --wait \
    && xcrun stapler staple "Send to Pal.app" && rm notarize.zip)
fi
(cd "$OUT" && ditto -c -k --keepParent "Send to Pal.app" "$REPO/build/send-to-pal-safari.zip")
echo "== done: $REPO/build/send-to-pal-safari.zip"

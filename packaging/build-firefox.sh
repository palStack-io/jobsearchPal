#!/bin/bash
# Builds Send to Pal for Firefox from extension/ (2026-12-10). Firefox installs only add-ons Mozilla has signed, so:
#   packaging/build-firefox.sh
#     -> build/send-to-pal-firefox.zip, unsigned: Firefox loads it only for testing (about:debugging, This Firefox,
#        Load Temporary Add-on), and forgets it on restart.
#   WEB_EXT_API_KEY=... WEB_EXT_API_SECRET=... packaging/build-firefox.sh
#     -> also build/send-to-pal-firefox.xpi, signed by Mozilla as an unlisted add-on (not in the add-ons store; usually
#        minutes). The key and secret come from addons.mozilla.org > Developer Hub > Manage API Keys. Never commit them.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/build/firefox"
WEB_EXT="npx --yes web-ext@10.9.0"
rm -rf "$OUT" && mkdir -p "$OUT"

echo "== lint"
$WEB_EXT lint --source-dir "$REPO/extension" --warnings-as-errors
echo "== package"
$WEB_EXT build --source-dir "$REPO/extension" --artifacts-dir "$OUT" --filename send-to-pal-firefox.zip --overwrite-dest
cp "$OUT/send-to-pal-firefox.zip" "$REPO/build/"

if [ -n "${WEB_EXT_API_KEY:-}" ] && [ -n "${WEB_EXT_API_SECRET:-}" ]; then
  echo "== sign (unlisted)"
  $WEB_EXT sign --source-dir "$REPO/extension" --artifacts-dir "$OUT" --channel unlisted
  cp "$(ls -t "$OUT"/*.xpi | head -1)" "$REPO/build/send-to-pal-firefox.xpi"
  echo "== done: $REPO/build/send-to-pal-firefox.xpi"
else
  echo "== done (unsigned): $REPO/build/send-to-pal-firefox.zip. Set WEB_EXT_API_KEY and WEB_EXT_API_SECRET to sign."
fi

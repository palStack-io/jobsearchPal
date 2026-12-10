#!/usr/bin/env bash
# Copy palstack-motion-kit's CSS face into jobsearchPal, unchanged:
#   scripts/vendor-motion-kit.sh <path to tools/palstack-motion-kit>
# -> autoapply/static/vendor/palstack-motion-kit/<VERSION>/{motion.css,motion-tokens.json,VERSION,SHA256SUMS}
# jobsearchPal is server-rendered (no React), so it takes motion.css and the tokens only; autoapply/motion.py turns the
# tokens into the --mk-* variables the kit's provider would write. Never edit the copy: change the kit, then run this.
set -euo pipefail
kit="$(cd "${1:?path to tools/palstack-motion-kit}" && pwd)"
repo="$(cd "$(dirname "$0")/.." && pwd)"
version="$(tr -d '[:space:]' < "$kit/VERSION")"
dest="$repo/autoapply/static/vendor/palstack-motion-kit/$version"
rm -rf "$dest"; mkdir -p "$dest"
cp "$kit/src/web/motion.css" "$dest/motion.css"
cp "$kit/tokens/motion-tokens.json" "$dest/motion-tokens.json"
cp "$kit/VERSION" "$dest/VERSION"
( cd "$dest" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS )
echo "vendored palstack-motion-kit $version (css) into $dest"

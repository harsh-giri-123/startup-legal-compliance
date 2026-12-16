#!/usr/bin/env bash
# End-to-end test of the Resolutions module (decisions, guided resolutions): real server + temporary database + headless Chromium.
set -uo pipefail
cd "$(dirname "$0")/../.."
CH=${CHROME:-$(ls ~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell | head -1)}
PORT=${PORT:-8783}
TMP=$(mktemp -d)
cp tests/browser/resolutions_test.html site/__resolutions_test.html
cp tests/browser/resolutions_test.js site/__resolutions_test.js
cp tests/browser/signin.js site/__signin.js
trap 'rm -f site/__resolutions_test.html site/__resolutions_test.js site/__signin.js; kill $SRV 2>/dev/null || true; rm -rf "$TMP"' EXIT
. tests/browser/_stack.sh
OUT=$("$CH" --no-sandbox --user-data-dir="$TMP/profile" --virtual-time-budget=120000 --dump-dom "http://127.0.0.1:$PORT/__resolutions_test.html" 2>/dev/null \
  | python3 -c "import sys,re,html;m=re.search(r'<pre id=\"log\">(.*?)</pre>',sys.stdin.read(),re.S);print(html.unescape(m.group(1)) if m else 'NO OUTPUT')")
echo "$OUT"
if grep -q Traceback "$TMP/server.log"; then echo "SERVER ERRORS:"; cat "$TMP/server.log"; exit 1; fi
grep -q "RESULT: ALL PASSED" <<<"$OUT"

#!/usr/bin/env bash
# The sign-in experience: page states, real OIDC redirects, organisation choice, session expiry.
set -uo pipefail
cd "$(dirname "$0")/../.."
CH=${CHROME:-$(ls ~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell | head -1)}
PORT=${PORT:-8775}
TMP=$(mktemp -d)
cp tests/browser/auth_test.html site/__auth_test.html
cp tests/browser/auth_test.js site/__auth_test.js
trap 'rm -f site/__auth_test.html site/__auth_test.js; kill $SRV 2>/dev/null || true; rm -rf "$TMP"' EXIT
. tests/browser/_stack.sh
OUT=$("$CH" --no-sandbox --user-data-dir="$TMP/profile" --virtual-time-budget=120000 --dump-dom "http://127.0.0.1:$PORT/__auth_test.html" 2>/dev/null \
  | python3 -c "import sys,re,html;m=re.search(r'<pre id=\"log\">(.*?)</pre>',sys.stdin.read(),re.S);print(html.unescape(m.group(1)) if m else 'NO OUTPUT')")
echo "$OUT"
if grep -q Traceback "$TMP/server.log"; then echo "SERVER ERRORS:"; cat "$TMP/server.log"; exit 1; fi
grep -q "RESULT: ALL PASSED" <<<"$OUT"

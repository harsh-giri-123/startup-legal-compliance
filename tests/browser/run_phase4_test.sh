#!/usr/bin/env bash
# End-to-end test of Phase 4 governance and documents: real server + temporary database + headless Chromium.
set -uo pipefail
cd "$(dirname "$0")/../.."
CH=${CHROME:-$(ls ~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell | head -1)}
PORT=${PORT:-8771}
TMP=$(mktemp -d)
cp tests/browser/phase4_test.html site/__phase4_test.html
cp tests/browser/phase4_test.js site/__phase4_test.js
trap 'rm -f site/__phase4_test.html site/__phase4_test.js; kill $SRV 2>/dev/null || true; rm -rf "$TMP"' EXIT
python3 -m server --db "$TMP/e2e.db" --port "$PORT" >"$TMP/server.log" 2>&1 & SRV=$!
for i in $(seq 1 50); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.2; done
OUT=$("$CH" --no-sandbox --user-data-dir="$TMP/profile" --virtual-time-budget=120000 --dump-dom "http://127.0.0.1:$PORT/__phase4_test.html" 2>/dev/null \
  | python3 -c "import sys,re,html;m=re.search(r'<pre id=\"log\">(.*?)</pre>',sys.stdin.read(),re.S);print(html.unescape(m.group(1)) if m else 'NO OUTPUT')")
echo "$OUT"
if grep -q Traceback "$TMP/server.log"; then echo "SERVER ERRORS:"; cat "$TMP/server.log"; exit 1; fi
grep -q "RESULT: ALL PASSED" <<<"$OUT"

#!/usr/bin/env bash
# Runs the sample-data acceptance test in headless Chromium (Playwright's bundled build) against site/.
set -euo pipefail
cd "$(dirname "$0")/../.."
CH=${CHROME:-$(ls ~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell | head -1)}
PORT=${PORT:-8766}
cp tests/browser/sample_data_test.html site/__sample_test.html
trap 'rm -f site/__sample_test.html; kill $SRV 2>/dev/null || true' EXIT
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory site >/dev/null 2>&1 & SRV=$!
sleep 1
OUT=$("$CH" --no-sandbox --virtual-time-budget=30000 --dump-dom "http://127.0.0.1:$PORT/__sample_test.html" 2>/dev/null \
  | python3 -c "import sys,re,html;m=re.search(r'<pre id=\"log\">(.*?)</pre>',sys.stdin.read(),re.S);print(html.unescape(m.group(1)) if m else 'NO OUTPUT')")
echo "$OUT"
grep -q "RESULT: ALL PASSED" <<<"$OUT"

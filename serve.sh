#!/usr/bin/env sh
# Rebuild the knowledge base and serve the explorer site locally.
set -e
cd "$(dirname "$0")"
python3 src/build.py >/dev/null
PORT="${1:-8080}"
echo "Serving http://localhost:$PORT  (Ctrl+C to stop)"
exec python3 -m http.server "$PORT" --bind 127.0.0.1 --directory site

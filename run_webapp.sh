#!/usr/bin/env bash
# Launch Transcriber Pro (local web app) and open it in the browser.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8000}"
URL="http://127.0.0.1:${PORT}"

# Use the project virtualenv if present, otherwise fall back to system python3.
if [ -x "$HERE/.venv/bin/python" ]; then
  PY="$HERE/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

cd "$HERE/webapp"

# Open the browser once the server is up (best-effort, in the background).
( for _ in $(seq 1 60); do
    if curl -s -o /dev/null "$URL/api/jobs" 2>/dev/null; then
      command -v open >/dev/null && open "$URL" || true
      break
    fi
    sleep 0.5
  done ) &

echo "Transcriber Pro → $URL  (Ctrl-C to stop)"
exec "$PY" -m uvicorn app:app --host 127.0.0.1 --port "$PORT"

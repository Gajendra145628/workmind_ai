#!/usr/bin/env bash
# Start the WorkMind API and the Streamlit UI together. Ctrl+C stops both.
#
# Usage (from anywhere, inside WSL):  bash scripts/dev.sh
# Ports can be changed with API_PORT / UI_PORT; the venv path with WORKMIND_VENV.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${WORKMIND_VENV:-$HOME/.venvs/workmind}"
API_PORT="${API_PORT:-8001}"
UI_PORT="${UI_PORT:-8501}"

cd "$REPO_ROOT"
# shellcheck source=/dev/null
source "$VENV/bin/activate"

port_in_use() { ss -ltn "sport = :$1" | grep -q LISTEN; }
for port in "$API_PORT" "$UI_PORT"; do
  if port_in_use "$port"; then
    echo "Port $port is already in use. Is WorkMind already running? Stop it first." >&2
    exit 1
  fi
done

alembic upgrade head

uvicorn app.main:app --app-dir backend --reload --port "$API_PORT" &
API_PID=$!
trap 'echo; echo "Stopping API..."; kill "$API_PID" 2>/dev/null; wait "$API_PID" 2>/dev/null || true' EXIT

echo "API:     http://localhost:$API_PORT/docs"
echo "UI:      http://localhost:$UI_PORT"
echo "Press Ctrl+C to stop both."

# The UI shows times in the same timezone the API uses for due dates.
UI_TIMEZONE="$(sed -n 's/^TIMEZONE=//p' .env 2>/dev/null | tail -n 1 | tr -d '\r"' || true)"

WORKMIND_TIMEZONE="${TIMEZONE:-$UI_TIMEZONE}" WORKMIND_API_URL="http://localhost:$API_PORT" streamlit run ui/app.py \
  --server.port "$UI_PORT" --server.headless true --browser.gatherUsageStats false

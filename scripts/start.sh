#!/usr/bin/env bash
# Start the MedNav AI backend (port 8000) and frontend (port 3000). Usage: scripts/start.sh [--setup]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
py="$root/backend/.venv/bin/python"
if [[ "${1:-}" == "--setup" || ! -x "$py" ]]; then
  python3 -m venv "$root/backend/.venv"
  "$py" -m pip install -r "$root/backend/requirements.txt"
  echo "Optional ML stack: $py -m pip install -r backend/requirements-ml.txt"
fi
[[ -d "$root/frontend/node_modules" ]] || (cd "$root/frontend" && npm install)
(cd "$root" && "$py" -m uvicorn app.main:app --app-dir backend --port 8000) &
(cd "$root" && npm --prefix frontend run dev) &
echo "Backend  http://localhost:8000/docs"
echo "Frontend http://localhost:3000"
wait

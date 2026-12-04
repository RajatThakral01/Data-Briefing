#!/bin/bash
# Start the backend (port 8000) and frontend (port 3000) for local development.
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

(cd "$ROOT/backend" && ./venv/bin/python -m uvicorn app.main:app --port 8000 --reload) &
BACKEND_PID=$!
(cd "$ROOT/frontend" && npm run dev) &
FRONTEND_PID=$!

trap 'kill $BACKEND_PID $FRONTEND_PID 2>/dev/null' EXIT INT TERM
echo "Backend:  http://localhost:8000"
echo "Frontend: http://localhost:3000"
wait

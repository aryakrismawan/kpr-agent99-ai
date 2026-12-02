#!/bin/sh
# Local development without Docker: SQLite + in-process scheduler + mock provider.
#   cd backend && ./scripts/start-dev.sh
set -eu
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
[ -x "$PY" ] || PY=".venv/Scripts/python.exe"   # Windows venv layout (Git Bash)
"$PY" -m alembic upgrade head
"$PY" -m app.seed
exec "$PY" -m uvicorn app.main:app --reload --port "${PORT:-8000}"

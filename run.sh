#!/usr/bin/env bash
# One-command start: creates venv, installs deps, ingests (first run), serves UI on :8000
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
source .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
if [ ! -d data/chroma ] || [ "${REINGEST:-0}" = "1" ]; then python -m scripts.ingest; fi
echo "Open http://localhost:${PORT:-8000}"
exec uvicorn app.server:app --host 127.0.0.1 --port "${PORT:-8000}"

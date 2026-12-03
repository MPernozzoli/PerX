#!/bin/sh
set -eu

API_PORT="${PORT:-8080}"

# The DB endpoint (Supabase pooler, session mode) caps total clients. During a
# deploy the previous instance still holds connections, so a first attempt can be
# refused: retry instead of crash-looping the whole release.
echo "[Render] Running database migrations"
attempt=1
until alembic -c migrations/alembic.ini upgrade head; do
  if [ "$attempt" -ge 8 ]; then
    echo "[Render] Migrations failed after $attempt attempts" >&2
    exit 1
  fi
  echo "[Render] Migration attempt $attempt failed, retrying in 15s"
  attempt=$((attempt + 1))
  sleep 15
done

echo "[Render] Starting FastAPI on 0.0.0.0:${API_PORT}"
exec uvicorn app.main:app --host 0.0.0.0 --port "$API_PORT"

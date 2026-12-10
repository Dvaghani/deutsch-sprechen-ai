#!/bin/sh
# Container start: fetch the speech models once (idempotent), bring the database to the latest
# migration, mirror content/ into it, then serve the API with one worker (models load once).
set -eu

cd /app
python backend/scripts/download_models.py
alembic -c backend/alembic.ini upgrade head
python backend/scripts/content_load.py

# Only Caddy reaches this port (it is not published), so its forwarded headers are trusted.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 \
    --proxy-headers --forwarded-allow-ips '*' --timeout-graceful-shutdown 20

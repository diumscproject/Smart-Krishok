#!/bin/sh
# Wait for the database and the mock CBS, seed on first start (SEED_ON_START=true), then serve.
set -e
python - <<'PY'
import os, time, httpx
from sqlalchemy import create_engine, text
url = os.environ.get("DATABASE_URL", "")
for i in range(60):
    try:
        create_engine(url).connect().execute(text("SELECT 1")); break
    except Exception as e:
        print("waiting for database...", e.__class__.__name__); time.sleep(2)
cbs = os.environ.get("CBS_URL", "http://mock-cbs:8001")
for i in range(60):
    try:
        httpx.get(cbs + "/health", timeout=2).raise_for_status(); break
    except Exception:
        print("waiting for mock CBS..."); time.sleep(2)
PY
if [ "${SEED_ON_START:-true}" = "true" ]; then
  python -m app.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers

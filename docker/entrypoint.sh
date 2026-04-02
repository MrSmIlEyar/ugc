#!/bin/sh
set -eu

if [ -n "${POSTGRES_DB:-}" ]; then
python - <<'PY'
import os
import time

import psycopg


dsn = {
    "dbname": os.getenv("POSTGRES_DB"),
    "user": os.getenv("POSTGRES_USER"),
    "password": os.getenv("POSTGRES_PASSWORD"),
    "host": os.getenv("POSTGRES_HOST", "db"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
}

for attempt in range(30):
    try:
        with psycopg.connect(**dsn):
            print("PostgreSQL is ready")
            break
    except Exception as exc:
        if attempt == 29:
            raise
        print(f"Waiting for PostgreSQL: {exc}")
        time.sleep(2)
PY
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"

#!/bin/sh
set -e

# Write the Firebase service account from an env var to a file if requested.
# (FIREBASE_CREDENTIALS / FIREBASE_SERVICE_ACCOUNT_JSON as raw JSON also work
# directly without this.)
if [ -n "$FIREBASE_CREDENTIALS_BASE64" ] && [ -z "$FIREBASE_CREDENTIALS_FILE" ]; then
  export FIREBASE_CREDENTIALS_FILE=/tmp/firebase-service-account.json
  echo "$FIREBASE_CREDENTIALS_BASE64" | base64 -d > "$FIREBASE_CREDENTIALS_FILE"
fi

# Wait for Postgres to accept connections before migrating.
if [ -n "$DATABASE_URL" ]; then
  python - <<'PY'
import os, sys, time
import dj_database_url, psycopg2

cfg = dj_database_url.parse(os.environ["DATABASE_URL"])
for attempt in range(1, 31):
    try:
        psycopg2.connect(
            dbname=cfg["NAME"], user=cfg["USER"], password=cfg["PASSWORD"],
            host=cfg["HOST"], port=cfg["PORT"] or 5432, connect_timeout=3,
        ).close()
        print("Database is ready.")
        break
    except psycopg2.OperationalError as exc:
        print(f"Waiting for database ({attempt}/30): {exc}".strip())
        time.sleep(2)
else:
    sys.exit("Database never became ready.")
PY
fi

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  python manage.py migrate --noinput
fi

exec "$@"

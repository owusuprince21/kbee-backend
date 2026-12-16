#!/bin/sh
set -e

# Write the Firebase service account from an env var to a file if requested.
# (FIREBASE_CREDENTIALS / FIREBASE_SERVICE_ACCOUNT_JSON as raw JSON also work
# directly without this.)
# Tolerates quotes, spaces and line breaks added by env editors. A broken value
# logs a warning and the API still starts (only customer sign-in is affected).
if [ -n "$FIREBASE_CREDENTIALS_BASE64" ] && [ -z "$FIREBASE_CREDENTIALS_FILE" ]; then
  if python - <<'PY'
import base64, binascii, json, os, re, sys

raw = os.environ["FIREBASE_CREDENTIALS_BASE64"].strip().strip("\"'")
raw = re.sub(r"\s+", "", raw)
raw += "=" * (-len(raw) % 4)
try:
    data = base64.b64decode(raw, validate=True)
    info = json.loads(data)
    if info.get("type") != "service_account" or not info.get("private_key"):
        raise ValueError("not a service-account key")
except (binascii.Error, ValueError) as exc:
    print(
        "WARNING: FIREBASE_CREDENTIALS_BASE64 is not a valid base64-encoded service-account "
        f"JSON ({exc.__class__.__name__}: {str(exc)[:80]}). Starting without Firebase; "
        "customer sign-in will fail until it is fixed.",
        file=sys.stderr,
    )
    sys.exit(1)
path = "/tmp/firebase-service-account.json"
with open(path, "wb") as fh:
    fh.write(data)
os.chmod(path, 0o600)
print(f"Firebase credentials loaded (project {info.get('project_id')}).")
PY
  then
    export FIREBASE_CREDENTIALS_FILE=/tmp/firebase-service-account.json
  fi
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

# Show which hostnames Django accepts (a 400 Bad Request usually means the
# domain is missing here; set ALLOWED_HOSTS or SITE_BASE_URL).
python -c "import django; django.setup(); from django.conf import settings; print('Allowed hosts:', ', '.join(settings.ALLOWED_HOSTS))" || true

exec "$@"

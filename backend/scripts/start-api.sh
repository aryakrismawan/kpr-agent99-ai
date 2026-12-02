#!/bin/sh
# API entrypoint: apply migrations (retrying until the database accepts connections),
# optionally seed, then serve with uvicorn.
#   SEED_ON_START=true     run `python -m app.seed` (admin user; demo data only when APP_MODE=demo)
#   WEB_CONCURRENCY=N      uvicorn workers (forced to 1 unless TASK_BACKEND=celery, because the
#                          in-process scheduler would otherwise run once per worker)
#   ACCESS_LOG=true        enable uvicorn access logs (off by default: query strings can hold PII)
set -eu

attempt=0
until python -m alembic upgrade head; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge "${DB_WAIT_ATTEMPTS:-20}" ]; then
    echo "start-api: database migrations failed after $attempt attempts" >&2
    exit 1
  fi
  echo "start-api: database not ready (attempt $attempt), retrying in 3s" >&2
  sleep 3
done

if [ "${SEED_ON_START:-false}" = "true" ]; then
  python -m app.seed
fi

workers="${WEB_CONCURRENCY:-2}"
if [ "${TASK_BACKEND:-inprocess}" != "celery" ]; then
  workers=1
fi

access_log="--no-access-log"
if [ "${ACCESS_LOG:-false}" = "true" ]; then
  access_log="--access-log"
fi

exec uvicorn app.main:app \
  --host 0.0.0.0 --port "${PORT:-8000}" \
  --workers "$workers" \
  --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
  "$access_log"

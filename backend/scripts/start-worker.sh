#!/bin/sh
# Celery worker: executes initiate_call / simulate_mock_call / scheduler_tick tasks.
set -eu
exec celery -A app.workers.celery_app worker \
  --loglevel "${LOG_LEVEL:-INFO}" \
  --concurrency "${CELERY_CONCURRENCY:-8}" \
  --hostname "worker@%h"

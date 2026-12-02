#!/bin/sh
# Celery beat: enqueues scheduler_tick every SCHEDULER_TICK_SECONDS. Run exactly ONE beat.
set -eu
exec celery -A app.workers.celery_app beat \
  --loglevel "${LOG_LEVEL:-INFO}" \
  --schedule /tmp/celerybeat-schedule

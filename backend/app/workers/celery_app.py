"""Celery app (used with TASK_BACKEND=celery in docker-compose / production).

worker:  celery -A app.workers.celery_app worker -l info
beat:    celery -A app.workers.celery_app beat -l info
"""
from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.workers import tasks

_s = get_settings()
configure_logging(_s.LOG_LEVEL)

celery_app = Celery("kpr", broker=_s.REDIS_URL, backend=_s.REDIS_URL)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "scheduler-tick": {"task": "kpr.scheduler_tick", "schedule": float(_s.SCHEDULER_TICK_SECONDS)},
    },
)

for _name, _fn in tasks.TASKS.items():
    celery_app.task(name=f"kpr.{_name}")(_fn)

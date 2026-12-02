"""Task dispatch abstraction: celery (prod), in-process thread pool (dev), or sync (tests)."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.core.config import get_settings

log = logging.getLogger(__name__)
_executor: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=get_settings().INPROCESS_WORKERS, thread_name_prefix="kpr-task")
        return _executor


def _run(name: str, args: tuple, kwargs: dict) -> None:
    from app.workers.tasks import TASKS

    try:
        TASKS[name](*args, **kwargs)
    except Exception:  # noqa: BLE001
        log.exception("task %s failed", name)


def dispatch(name: str, *args: Any, **kwargs: Any) -> None:
    backend = get_settings().TASK_BACKEND
    if backend == "sync":
        from app.workers.tasks import TASKS

        TASKS[name](*args, **kwargs)
    elif backend == "celery":
        from app.workers.celery_app import celery_app

        celery_app.send_task(f"kpr.{name}", args=list(args), kwargs=kwargs)
    else:
        _get_executor().submit(_run, name, args, kwargs)


def shutdown() -> None:
    global _executor
    with _lock:
        if _executor is not None:
            _executor.shutdown(wait=False, cancel_futures=True)
            _executor = None

"""Task functions — identical code path for Celery, in-process and sync execution."""
from __future__ import annotations

from typing import Any, Callable


def initiate_call(call_id: int) -> None:
    from app.services.calls import initiate_call as _impl

    _impl(call_id)


def simulate_mock_call(call_id: int) -> None:
    from app.services.calls import simulate_mock_call as _impl

    _impl(call_id)


def scheduler_tick() -> dict:
    from app.services.scheduler import run_tick

    return run_tick()


TASKS: dict[str, Callable[..., Any]] = {
    "initiate_call": initiate_call,
    "simulate_mock_call": simulate_mock_call,
    "scheduler_tick": scheduler_tick,
}

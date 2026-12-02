"""Runtime-editable settings (stored in app_settings) layered over env defaults."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.models import AppSetting, AuditLog
from app.qualification.scoring import ScoringRules

SCORING_KEY = "scoring_rules"
GENERAL_KEY = "general"
SCHEDULER_KEY = "scheduler_state"


def _get(db: Session, key: str) -> dict[str, Any]:
    row = db.get(AppSetting, key)
    return dict(row.value) if row and row.value else {}


def _put(db: Session, key: str, value: dict[str, Any]) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value, updated_at=utcnow()))
    else:
        row.value = value
        row.updated_at = utcnow()
    db.flush()


def get_scoring_rules(db: Session) -> ScoringRules:
    return ScoringRules(**_get(db, SCORING_KEY))


def set_scoring_rules(db: Session, rules: ScoringRules) -> ScoringRules:
    if rules.warm_min >= rules.hot_min:
        raise ValueError("warm_min must be lower than hot_min")
    _put(db, SCORING_KEY, rules.model_dump())
    return rules


def get_general(db: Session) -> dict[str, Any]:
    s = get_settings()
    stored = _get(db, GENERAL_KEY)
    defaults = {
        "daily_call_limit": s.DAILY_CALL_LIMIT,
        "max_retries": s.MAX_RETRIES,
        "retry_interval_minutes": s.RETRY_INTERVAL_MINUTES,
        "max_concurrent_calls": s.MAX_CONCURRENT_CALLS,
        "calling_timezone": s.CALLING_TIMEZONE,
        "calling_start_time": s.CALLING_START_TIME,
        "calling_end_time": s.CALLING_END_TIME,
        "calling_days": s.calling_days_list,
    }
    defaults.update(stored.get("defaults", {}))
    return {
        "defaults": defaults,
        "data_retention_days": stored.get("data_retention_days", s.DATA_RETENTION_DAYS),
        "company_name": stored.get("company_name", s.COMPANY_NAME),
        "agent_name": stored.get("agent_name", s.AGENT_NAME),
    }


def set_general(db: Session, patch: dict[str, Any]) -> dict[str, Any]:
    stored = _get(db, GENERAL_KEY)
    if patch.get("defaults"):
        d = dict(stored.get("defaults", {}))
        d.update({k: v for k, v in patch["defaults"].items() if v is not None})
        stored["defaults"] = d
    for k in ("data_retention_days", "company_name", "agent_name"):
        if patch.get(k) is not None:
            stored[k] = patch[k]
    _put(db, GENERAL_KEY, stored)
    return get_general(db)


def get_scheduler_state(db: Session) -> dict[str, Any]:
    return _get(db, SCHEDULER_KEY)


def set_scheduler_state(db: Session, value: dict[str, Any]) -> None:
    _put(db, SCHEDULER_KEY, value)


def audit(db: Session, user_id: int | None, action: str, entity: str, entity_id: int | None = None,
          detail: dict[str, Any] | None = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, entity=entity, entity_id=entity_id, detail=detail or {}))

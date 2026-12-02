"""Data-retention policy: purge conversation content older than DATA_RETENTION_DAYS."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models import Call, LeadQualification, WebhookEvent
from app.services import app_settings

log = logging.getLogger(__name__)


def apply_retention(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    days = int(app_settings.get_general(db)["data_retention_days"])
    cutoff = now - timedelta(days=days)
    calls = db.execute(
        update(Call).where(Call.created_at < cutoff, Call.transcript.is_not(None))
        .values(transcript=None, recording_url=None)
    ).rowcount or 0
    quals = 0
    for q in db.scalars(select(LeadQualification).where(LeadQualification.created_at < cutoff)):
        if q.extracted_data and "evidence" in q.extracted_data:
            data = dict(q.extracted_data)
            data.pop("evidence", None)
            q.extracted_data = data
            quals += 1
    hooks = db.execute(
        WebhookEvent.__table__.delete().where(WebhookEvent.received_at < cutoff)
    ).rowcount or 0
    if calls or quals or hooks:
        log.info("retention purge: %s transcripts, %s evidence sets, %s webhook logs", calls, quals, hooks)
    return {"transcripts": calls, "evidence": quals, "webhook_events": hooks}

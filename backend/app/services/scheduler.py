"""Campaign scheduler: selects up to the daily limit of eligible call attempts, respecting the
calling window, concurrency, retries/callbacks and dial-time eligibility."""
from __future__ import annotations

import logging
import threading
from collections import Counter
from datetime import datetime

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import in_calling_window, local_day_bounds_utc, utcnow
from app.db.session import session_scope
from app.domain.enums import CampaignLeadStatus, CampaignStatus, ContactEligibility
from app.models import Call, Campaign, CampaignLead
from app.services import app_settings
from app.services.calls import ACTIVE_STATUS_VALUES, create_call, has_active_call
from app.services.compliance import refresh_eligibility

log = logging.getLogger(__name__)

DUE_STATUSES = [CampaignLeadStatus.PENDING.value, CampaignLeadStatus.RETRY_SCHEDULED.value,
                CampaignLeadStatus.CALLBACK_SCHEDULED.value]
OPEN_STATUSES = DUE_STATUSES + [CampaignLeadStatus.QUEUED.value, CampaignLeadStatus.IN_PROGRESS.value]


def attempts_today(db: Session, campaign: Campaign, now: datetime) -> int:
    start, end = local_day_bounds_utc(campaign.timezone, now)
    return db.scalar(select(func.count(Call.id)).where(
        Call.campaign_id == campaign.id, Call.created_at >= start, Call.created_at < end)) or 0


def active_calls(db: Session, campaign_id: int) -> int:
    return db.scalar(select(func.count(Call.id)).where(
        Call.campaign_id == campaign_id, Call.call_status.in_(ACTIVE_STATUS_VALUES))) or 0


def in_window(campaign: Campaign, now: datetime) -> bool:
    return in_calling_window(now, campaign.timezone, campaign.calling_start_time, campaign.calling_end_time,
                             campaign.calling_days)


def select_calls(
    db: Session, now: datetime | None = None, *, campaign_id: int | None = None, ignore_window: bool = False,
    max_new: int | None = None,
) -> tuple[list[int], Counter]:
    """Create QUEUED call rows for due, eligible campaign leads. Caller commits then dispatches."""
    now = now or utcnow()
    skipped: Counter = Counter()
    new_ids: list[int] = []
    q = select(Campaign).where(Campaign.status == CampaignStatus.ACTIVE.value)
    if campaign_id is not None:
        q = q.where(Campaign.id == campaign_id)
    for c in db.scalars(q).all():
        if not ignore_window and not in_window(c, now):
            skipped["outside_calling_window"] += 1
            continue
        remaining = c.daily_call_limit - attempts_today(db, c, now)
        if remaining <= 0:
            skipped["daily_limit_reached"] += 1
            continue
        slots = c.max_concurrent_calls - active_calls(db, c.id)
        if slots <= 0:
            skipped["concurrency_full"] += 1
            continue
        n = min(remaining, slots)
        if max_new is not None:
            n = min(n, max_new - len(new_ids))
        if n <= 0:
            continue
        candidates = db.scalars(
            select(CampaignLead)
            .where(CampaignLead.campaign_id == c.id, CampaignLead.status.in_(DUE_STATUSES),
                   or_(CampaignLead.next_attempt_at.is_(None), CampaignLead.next_attempt_at <= now))
            .order_by(case((CampaignLead.status == CampaignLeadStatus.CALLBACK_SCHEDULED.value, 0), else_=1),
                      CampaignLead.priority.desc(), CampaignLead.next_attempt_at.asc().nulls_first(), CampaignLead.id.asc())
            .limit(n * 3 + 10)
        ).all()
        picked = 0
        for cl in candidates:
            if picked >= n:
                break
            lead = cl.lead
            status = refresh_eligibility(db, lead)
            if status != ContactEligibility.ELIGIBLE:
                cl.status = CampaignLeadStatus.EXCLUDED
                cl.excluded_reason = status.value.lower()
                skipped[f"ineligible_{status.value.lower()}"] += 1
                continue
            if has_active_call(db, lead.id):
                skipped["already_in_call"] += 1
                continue
            call = create_call(db, lead, c, cl, is_callback=cl.status == CampaignLeadStatus.CALLBACK_SCHEDULED)
            new_ids.append(call.id)
            picked += 1
        # campaign completion
        open_left = db.scalar(select(func.count(CampaignLead.id)).where(
            CampaignLead.campaign_id == c.id, CampaignLead.status.in_(OPEN_STATUSES)))
        if not open_left and active_calls(db, c.id) == 0 and picked == 0:
            c.status = CampaignStatus.COMPLETED
            c.stopped_at = now
            log.info("campaign %s completed", c.id)
    return new_ids, skipped


def run_tick(now: datetime | None = None, *, campaign_id: int | None = None, ignore_window: bool = False) -> dict:
    from app.services.pipeline import sweep_stale_calls
    from app.services.retention import apply_retention
    from app.workers.dispatch import dispatch

    now = now or utcnow()
    with session_scope() as db:
        swept = sweep_stale_calls(db, now)
        new_ids, skipped = select_calls(db, now, campaign_id=campaign_id, ignore_window=ignore_window)
        state = app_settings.get_scheduler_state(db)
        last_retention = state.get("last_retention_date")
        today = now.date().isoformat()
        if last_retention != today:
            apply_retention(db, now)
            state["last_retention_date"] = today
        state["last_tick_at"] = now.isoformat()
        state["last_result"] = {"queued": len(new_ids), "skipped": dict(skipped), "swept": swept}
        app_settings.set_scheduler_state(db, state)
    for cid in new_ids:
        dispatch("initiate_call", cid)
    return {"queued": len(new_ids), "initiated": len(new_ids), "skipped": dict(skipped), "swept": swept}


# --------------------------------------------------------------------------- in-process loop

_thread: threading.Thread | None = None
_stop = threading.Event()


def _loop(interval: int) -> None:
    log.info("in-process scheduler started (every %ss)", interval)
    while not _stop.wait(interval):
        try:
            run_tick()
        except Exception:  # noqa: BLE001
            log.exception("scheduler tick failed")


def start_inprocess_scheduler() -> None:
    global _thread
    s = get_settings()
    if _thread is not None or not s.ENABLE_INPROCESS_SCHEDULER or s.TASK_BACKEND != "inprocess":
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(s.SCHEDULER_TICK_SECONDS,), daemon=True, name="kpr-scheduler")
    _thread.start()


def stop_inprocess_scheduler() -> None:
    global _thread
    _stop.set()
    _thread = None


def scheduler_mode() -> str:
    s = get_settings()
    if s.TASK_BACKEND == "celery":
        return "celery-beat"
    if s.TASK_BACKEND == "inprocess" and s.ENABLE_INPROCESS_SCHEDULER:
        return "in-process"
    return "manual"

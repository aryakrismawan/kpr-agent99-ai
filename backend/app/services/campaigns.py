"""Campaign management: CRUD, lifecycle (start/pause/stop), lead assignment, stats."""
from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.domain.enums import (
    CallOutcome,
    CallStatus,
    CampaignLeadStatus,
    CampaignStatus,
    ContactEligibility,
    LanguageMode,
)
from app.models import Call, Campaign, CampaignLead, Lead
from app.services import app_settings
from app.services.compliance import refresh_eligibility
from app.services.scheduler import active_calls, attempts_today, in_window
from app.voice.factory import PROVIDER_NAMES, get_voice_provider

EDITABLE = {"campaign_name", "description", "daily_call_limit", "calling_start_time", "calling_end_time",
            "calling_days", "timezone", "language_mode", "provider", "max_retries", "retry_interval_minutes",
            "max_concurrent_calls"}


class CampaignError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def _validate(data: dict[str, Any]) -> None:
    if "provider" in data and data["provider"] not in PROVIDER_NAMES:
        raise CampaignError(f"provider must be one of {', '.join(PROVIDER_NAMES)}", 422)
    if "timezone" in data:
        try:
            ZoneInfo(data["timezone"])
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise CampaignError("invalid timezone", 422) from exc
    if "language_mode" in data:
        LanguageMode(data["language_mode"])
    for k in ("calling_start_time", "calling_end_time"):
        if k in data:
            try:
                h, m = str(data[k]).split(":")
                assert 0 <= int(h) <= 23 and 0 <= int(m) <= 59
                data[k] = f"{int(h):02d}:{int(m):02d}"
            except (ValueError, AssertionError) as exc:
                raise CampaignError(f"{k} must be HH:MM", 422) from exc
    if "calling_start_time" in data and "calling_end_time" in data and data["calling_start_time"] >= data["calling_end_time"]:
        raise CampaignError("calling_start_time must be before calling_end_time", 422)
    if "calling_days" in data:
        days = data["calling_days"]
        if not isinstance(days, list) or not days or any(d not in range(7) for d in days):
            raise CampaignError("calling_days must be a non-empty list of 0-6 (Mon=0)", 422)
    if data.get("daily_call_limit") is not None and not (1 <= int(data["daily_call_limit"]) <= 10000):
        raise CampaignError("daily_call_limit must be between 1 and 10000", 422)
    if data.get("max_concurrent_calls") is not None and not (1 <= int(data["max_concurrent_calls"]) <= 100):
        raise CampaignError("max_concurrent_calls must be between 1 and 100", 422)
    if data.get("max_retries") is not None and not (0 <= int(data["max_retries"]) <= 10):
        raise CampaignError("max_retries must be between 0 and 10", 422)


def create_campaign(db: Session, data: dict[str, Any], user_id: int | None) -> Campaign:
    d = app_settings.get_general(db)["defaults"]
    payload = {
        "daily_call_limit": d["daily_call_limit"], "calling_start_time": d["calling_start_time"],
        "calling_end_time": d["calling_end_time"], "calling_days": d["calling_days"], "timezone": d["calling_timezone"],
        "language_mode": LanguageMode.AUTO.value, "provider": get_settings().VOICE_PROVIDER,
        "max_retries": d["max_retries"], "retry_interval_minutes": d["retry_interval_minutes"],
        "max_concurrent_calls": d["max_concurrent_calls"],
    }
    payload.update({k: v for k, v in data.items() if k in EDITABLE and v is not None})
    if not (payload.get("campaign_name") or "").strip():
        raise CampaignError("campaign_name is required", 422)
    _validate(payload)
    c = Campaign(**{k: v for k, v in payload.items() if k != "language_mode"},
                 language_mode=LanguageMode(payload["language_mode"]), status=CampaignStatus.DRAFT,
                 created_by_id=user_id, created_at=utcnow())
    db.add(c)
    db.flush()
    return c


def update_campaign(db: Session, c: Campaign, patch: dict[str, Any]) -> Campaign:
    data = {k: v for k, v in patch.items() if k in EDITABLE and v is not None}
    merged = {"calling_start_time": c.calling_start_time, "calling_end_time": c.calling_end_time, **data}
    _validate(merged)
    if "provider" in data and c.status == CampaignStatus.ACTIVE and data["provider"] != c.provider:
        raise CampaignError("Pause the campaign before switching provider")
    for k, v in merged.items():
        if k in data or k in ("calling_start_time", "calling_end_time"):
            setattr(c, k, LanguageMode(v) if k == "language_mode" else v)
    db.flush()
    return c


def eligible_assigned(db: Session, campaign_id: int) -> int:
    return db.scalar(
        select(func.count(CampaignLead.id)).join(Lead, Lead.id == CampaignLead.lead_id).where(
            CampaignLead.campaign_id == campaign_id,
            CampaignLead.status.in_([CampaignLeadStatus.PENDING.value, CampaignLeadStatus.RETRY_SCHEDULED.value,
                                     CampaignLeadStatus.CALLBACK_SCHEDULED.value]),
            Lead.contact_eligibility_status == ContactEligibility.ELIGIBLE.value)
    ) or 0


def start_campaign(db: Session, c: Campaign) -> Campaign:
    settings = get_settings()
    if c.status in (CampaignStatus.ACTIVE,):
        return c
    if c.status == CampaignStatus.COMPLETED:
        raise CampaignError("Campaign is completed; assign new leads or create a new campaign")
    provider = get_voice_provider(c.provider, settings)
    if provider.is_real and not settings.ALLOW_REAL_CALLS:
        raise CampaignError(f"Provider '{c.provider}' places real phone calls but ALLOW_REAL_CALLS=false")
    if not provider.is_configured():
        raise CampaignError(f"Provider '{c.provider}' is not configured (missing: {', '.join(provider.missing_config())})")
    # Re-evaluate eligibility of assigned leads (consent may have changed)
    for cl in db.scalars(select(CampaignLead).where(CampaignLead.campaign_id == c.id,
                                                    CampaignLead.status == CampaignLeadStatus.PENDING.value)):
        refresh_eligibility(db, cl.lead)
    if eligible_assigned(db, c.id) == 0:
        raise CampaignError("No eligible leads assigned. Leads need documented consent and must not be on the DNC list.")
    c.status = CampaignStatus.ACTIVE
    c.started_at = c.started_at or utcnow()
    c.stopped_at = None
    db.flush()
    return c


def pause_campaign(db: Session, c: Campaign) -> Campaign:
    if c.status != CampaignStatus.ACTIVE:
        raise CampaignError("Only an active campaign can be paused")
    c.status = CampaignStatus.PAUSED
    db.flush()
    return c


def stop_campaign(db: Session, c: Campaign) -> Campaign:
    if c.status in (CampaignStatus.STOPPED, CampaignStatus.COMPLETED):
        raise CampaignError("Campaign already stopped")
    c.status = CampaignStatus.STOPPED
    c.stopped_at = utcnow()
    db.flush()
    return c


def assign_leads(db: Session, c: Campaign, lead_ids: list[int] | None, all_eligible: bool) -> dict[str, Any]:
    if c.status in (CampaignStatus.STOPPED, CampaignStatus.COMPLETED):
        raise CampaignError("Cannot assign leads to a stopped/completed campaign")
    if all_eligible:
        leads = db.scalars(select(Lead).where(Lead.contact_eligibility_status == ContactEligibility.ELIGIBLE.value)).all()
    else:
        leads = db.scalars(select(Lead).where(Lead.id.in_(lead_ids or []))).all()
        missing = set(lead_ids or []) - {ld.id for ld in leads}
    existing = set(db.scalars(select(CampaignLead.lead_id).where(CampaignLead.campaign_id == c.id)))
    assigned = 0
    skipped: list[dict[str, Any]] = []
    if not all_eligible:
        skipped += [{"lead_id": i, "reason": "not_found"} for i in sorted(missing)]
    for ld in leads:
        if ld.id in existing:
            skipped.append({"lead_id": ld.id, "reason": "already_assigned"})
            continue
        status = refresh_eligibility(db, ld)
        if status != ContactEligibility.ELIGIBLE:
            skipped.append({"lead_id": ld.id, "reason": status.value.lower()})
            continue
        db.add(CampaignLead(campaign_id=c.id, lead_id=ld.id, status=CampaignLeadStatus.PENDING))
        assigned += 1
    db.flush()
    return {"assigned": assigned, "skipped": skipped}


def campaign_stats(db: Session, c: Campaign) -> dict[str, Any]:
    now = utcnow()
    att = attempts_today(db, c, now)
    counts = dict(db.execute(select(CampaignLead.status, func.count(CampaignLead.id))
                             .where(CampaignLead.campaign_id == c.id).group_by(CampaignLead.status)).all())
    counts = {(k.value if hasattr(k, "value") else k): v for k, v in counts.items()}
    answered = db.scalar(select(func.count(Call.id)).where(
        Call.campaign_id == c.id, Call.call_status == CallStatus.COMPLETED.value,
        Call.call_outcome != CallOutcome.VOICEMAIL.value)) or 0
    qualified = db.scalar(select(func.count(Call.id)).where(
        Call.campaign_id == c.id, Call.call_outcome == CallOutcome.QUALIFIED_LEAD.value)) or 0
    total_calls = db.scalar(select(func.count(Call.id)).where(Call.campaign_id == c.id)) or 0
    return {
        "assigned_leads": sum(counts.values()),
        "eligible_leads": eligible_assigned(db, c.id),
        "status_counts": counts,
        "attempts_today": att,
        "remaining_today": max(0, c.daily_call_limit - att),
        "active_calls": active_calls(db, c.id),
        "calls_total": total_calls,
        "answered_total": answered,
        "qualified_total": qualified,
        "completed_leads": counts.get(CampaignLeadStatus.DONE.value, 0) + counts.get(CampaignLeadStatus.EXCLUDED.value, 0),
        "in_calling_window": in_window(c, now),
    }


def campaign_out(db: Session, c: Campaign) -> dict[str, Any]:
    return {
        "id": c.id, "campaign_name": c.campaign_name, "description": c.description,
        "daily_call_limit": c.daily_call_limit, "calling_start_time": c.calling_start_time,
        "calling_end_time": c.calling_end_time, "calling_days": c.calling_days, "timezone": c.timezone,
        "language_mode": c.language_mode.value, "provider": c.provider, "max_retries": c.max_retries,
        "retry_interval_minutes": c.retry_interval_minutes, "max_concurrent_calls": c.max_concurrent_calls,
        "status": c.status.value, "created_at": c.created_at, "started_at": c.started_at, "stopped_at": c.stopped_at,
        "stats": campaign_stats(db, c),
    }

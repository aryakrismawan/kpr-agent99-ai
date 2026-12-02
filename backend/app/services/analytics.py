"""Campaign KPIs computed from real call/lead data (no hardcoded metrics)."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import local_day_bounds_utc, utcnow
from app.domain.enums import (
    CallbackStatus,
    CallbackType,
    CallOutcome,
    CallStatus,
    ContactEligibility,
    CustomerInterest,
    LeadCategory,
)
from app.models import Call, Callback, Campaign, CampaignLead, Lead, LeadQualification

NOT_CONVERSATION = {CallOutcome.INCOMPLETE, CallOutcome.WRONG_PERSON, CallOutcome.PENDING}
INTERESTED = {CustomerInterest.HIGHLY_INTERESTED.value, CustomerInterest.INTERESTED.value}


def _rate(a: float, b: float) -> float:
    return round(a / b, 4) if b else 0.0


def _calls(db: Session, campaign_id: int | None) -> list[Call]:
    q = select(Call)
    if campaign_id:
        q = q.where(Call.campaign_id == campaign_id)
    return list(db.scalars(q).unique().all())


def _is_answered(c: Call) -> bool:
    return c.call_status == CallStatus.COMPLETED and c.call_outcome != CallOutcome.VOICEMAIL and c.end_reason != "voicemail"


def _is_conversation(c: Call) -> bool:
    return _is_answered(c) and c.call_outcome not in NOT_CONVERSATION


def _qual_by_call(db: Session, call_ids: list[int]) -> dict[int, dict]:
    if not call_ids:
        return {}
    out: dict[int, dict] = {}
    rows = db.execute(select(LeadQualification.call_id, LeadQualification.extracted_data, LeadQualification.id)
                      .where(LeadQualification.call_id.in_(call_ids)).order_by(LeadQualification.id)).all()
    for call_id, data, _ in rows:
        out[call_id] = data or {}
    return out


def _lead_scope(db: Session, campaign_id: int | None):
    q = select(Lead)
    if campaign_id:
        q = q.join(CampaignLead, CampaignLead.lead_id == Lead.id).where(CampaignLead.campaign_id == campaign_id)
    return q


def overview(db: Session, campaign_id: int | None = None, now: datetime | None = None) -> dict[str, Any]:
    s = get_settings()
    now = now or utcnow()
    start, end = local_day_bounds_utc(s.CALLING_TIMEZONE, now)
    calls = _calls(db, campaign_id)
    terminal = [c for c in calls if c.call_status.is_terminal]
    today = [c for c in calls if start <= c.created_at < end]
    answered = [c for c in terminal if _is_answered(c)]
    convo = [c for c in answered if _is_conversation(c)]
    quals = _qual_by_call(db, [c.id for c in convo])
    active_mortgage = sum(1 for c in convo if quals.get(c.id, {}).get("mortgage_status") == "ACTIVE_MORTGAGE")
    interested_calls = [c for c in convo if quals.get(c.id, {}).get("customer_interest") in INTERESTED]
    contacted_leads = {c.lead_id for c in convo}
    interested_leads = {c.lead_id for c in interested_calls}

    leads = db.scalars(_lead_scope(db, campaign_id)).unique().all()
    cat = defaultdict(int)
    for ld in leads:
        cat[ld.lead_category.value] += 1
    qualified = [ld for ld in leads if ld.lead_category in (LeadCategory.HOT, LeadCategory.WARM) and not ld.do_not_contact]
    cbq = select(func.count(Callback.id)).where(Callback.callback_type == CallbackType.HUMAN_CONSULTATION.value,
                                                Callback.callback_status != CallbackStatus.CANCELED.value)
    if campaign_id:
        cbq = cbq.where(Callback.campaign_id == campaign_id)
    bookings = db.scalar(cbq) or 0
    cost = round(sum(c.estimated_cost_usd or 0 for c in terminal), 4)
    durations = [c.call_duration for c in answered if c.call_duration]
    today_terminal = [c for c in today if c.call_status.is_terminal]
    answered_today = sum(1 for c in today_terminal if _is_answered(c))
    return {
        "total_leads": len(leads),
        "eligible_leads": sum(1 for ld in leads if ld.contact_eligibility_status == ContactEligibility.ELIGIBLE),
        "do_not_contact_leads": sum(1 for ld in leads if ld.do_not_contact),
        "calls_today": len(today),
        "answered_today": answered_today,
        "unanswered_today": len(today_terminal) - answered_today,
        "in_progress_calls": sum(1 for c in calls if not c.call_status.is_terminal),
        "calls_total": len(calls),
        "answered_total": len(answered),
        "connection_rate": _rate(len(answered), len(terminal)),
        "successful_conversations": len(convo),
        "successful_conversation_rate": _rate(len(convo), len(terminal)),
        "mortgage_identification_rate": _rate(active_mortgage, len(convo)),
        "interested_total": len(interested_leads),
        "interested_rate": _rate(len(interested_calls), len(convo)),
        "qualified_leads": len(qualified),
        "qualified_rate": _rate(len(qualified), len(contacted_leads)),
        "consultation_bookings": bookings,
        "booking_rate": _rate(bookings, len(contacted_leads)),
        "hot": cat[LeadCategory.HOT.value],
        "warm": cat[LeadCategory.WARM.value],
        "cold": cat[LeadCategory.COLD.value],
        "unscored": cat[LeadCategory.UNSCORED.value],
        "conversion_rate": _rate(len(interested_leads), len(contacted_leads)),
        "avg_call_duration": round(sum(durations) / len(durations), 1) if durations else 0.0,
        "estimated_cost_total_usd": cost,
        "cost_per_successful_conversation_usd": round(cost / len(convo), 4) if convo else 0.0,
        "cost_per_qualified_lead_usd": round(cost / len(qualified), 4) if qualified else 0.0,
        "demo_mode": s.APP_MODE == "demo",
        "voice_provider": s.VOICE_PROVIDER,
    }


def daily(db: Session, days: int = 14, campaign_id: int | None = None, now: datetime | None = None) -> list[dict]:
    s = get_settings()
    tz = ZoneInfo(s.CALLING_TIMEZONE)
    now = now or utcnow()
    days = max(1, min(days, 90))
    calls = _calls(db, campaign_id)
    quals = _qual_by_call(db, [c.id for c in calls if _is_conversation(c)])
    buckets: dict[str, dict[str, int]] = {}
    today_local = now.astimezone(tz).date()
    for i in range(days - 1, -1, -1):
        d = today_local - timedelta(days=i)
        buckets[d.isoformat()] = {"attempts": 0, "answered": 0, "unanswered": 0, "interested": 0, "qualified": 0}
    for c in calls:
        key = c.created_at.astimezone(tz).date().isoformat()
        b = buckets.get(key)
        if b is None:
            continue
        b["attempts"] += 1
        if c.call_status.is_terminal:
            if _is_answered(c):
                b["answered"] += 1
            else:
                b["unanswered"] += 1
        if quals.get(c.id, {}).get("customer_interest") in INTERESTED:
            b["interested"] += 1
        if c.call_outcome == CallOutcome.QUALIFIED_LEAD:
            b["qualified"] += 1
    return [{"date": k, **v, "success_rate": _rate(v["answered"], v["answered"] + v["unanswered"])}
            for k, v in buckets.items()]


def interest_distribution(db: Session, campaign_id: int | None = None) -> list[dict]:
    leads = db.scalars(_lead_scope(db, campaign_id)).unique().all()
    counts: dict[str, int] = defaultdict(int)
    for ld in leads:
        if ld.customer_interest != CustomerInterest.UNKNOWN:
            counts[ld.customer_interest.value] += 1
    order = [e.value for e in CustomerInterest if e != CustomerInterest.UNKNOWN]
    return [{"interest": k, "count": counts.get(k, 0)} for k in order]


def funnel(db: Session, campaign_id: int | None = None) -> list[dict]:
    calls = _calls(db, campaign_id)
    terminal = [c for c in calls if c.call_status.is_terminal]
    answered = [c for c in terminal if _is_answered(c)]
    convo = [c for c in answered if _is_conversation(c)]
    quals = _qual_by_call(db, [c.id for c in convo])
    # Each stage is a strict subset of the previous one.
    active = [c for c in convo if quals.get(c.id, {}).get("mortgage_status") == "ACTIVE_MORTGAGE"]
    interested = [c for c in active if quals.get(c.id, {}).get("customer_interest") in INTERESTED | {"MAYBE", "NEEDS_MORE_INFORMATION"}]
    qualified = [c for c in interested if c.call_outcome == CallOutcome.QUALIFIED_LEAD]
    booked_call_ids = set(db.scalars(select(Callback.call_id).where(
        Callback.callback_type == CallbackType.HUMAN_CONSULTATION.value,
        Callback.callback_status != CallbackStatus.CANCELED.value, Callback.call_id.is_not(None))))
    booked = [c for c in qualified if c.id in booked_call_ids]
    return [
        {"stage": "Attempted", "count": len(calls)},
        {"stage": "Connected", "count": len(answered)},
        {"stage": "Conversation", "count": len(convo)},
        {"stage": "Active mortgage", "count": len(active)},
        {"stage": "Interested", "count": len(interested)},
        {"stage": "Qualified", "count": len(qualified)},
        {"stage": "Consultation booked", "count": len(booked)},
    ]


def outcome_distribution(db: Session, campaign_id: int | None = None) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    for c in _calls(db, campaign_id):
        if c.call_status.is_terminal:
            counts[c.call_outcome.value] += 1
    return [{"outcome": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


def campaigns_summary(db: Session) -> list[dict]:
    out = []
    for camp in db.scalars(select(Campaign).order_by(Campaign.created_at.desc())).all():
        calls = _calls(db, camp.id)
        terminal = [c for c in calls if c.call_status.is_terminal]
        answered = [c for c in terminal if _is_answered(c)]
        qualified = sum(1 for c in calls if c.call_outcome == CallOutcome.QUALIFIED_LEAD)
        contacted = {c.lead_id for c in answered if _is_conversation(c)}
        out.append({
            "campaign_id": camp.id, "campaign_name": camp.campaign_name, "status": camp.status.value,
            "attempts": len(calls), "answered": len(answered), "qualified": qualified,
            "connection_rate": _rate(len(answered), len(terminal)),
            "conversion_rate": _rate(qualified, len(contacted)),
            "cost_usd": round(sum(c.estimated_cost_usd or 0 for c in terminal), 4),
        })
    return out

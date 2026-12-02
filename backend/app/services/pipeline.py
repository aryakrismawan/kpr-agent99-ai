"""Webhook processing -> call state machine -> qualification -> dispositions.

Idempotent and safe for duplicated / out-of-order provider events.
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import clamp_into_window, utcnow
from app.db.session import SessionLocal
from app.domain.enums import (
    CALL_STATUS_RANK,
    CallbackStatus,
    CallbackType,
    CallOutcome,
    CallStatus,
    CampaignLeadStatus,
    ConsentStatus,
    ConsentType,
    CustomerInterest,
    EventType,
    InterestType,
    LeadCategory,
    MortgageStatus,
    WebhookProcessingStatus,
)
from app.models import Call, Callback, CampaignLead, Lead, LeadQualification, WebhookEvent
from app.qualification.extractor import extract
from app.qualification.outcome import POSITIVE, determine_outcome
from app.qualification.schemas import ExtractionResult
from app.qualification.scoring import score_lead
from app.services import app_settings
from app.services.compliance import add_to_dnc, record_consent
from app.voice.base import NormalizedEvent, TranscriptTurn
from app.voice.factory import get_voice_provider

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- webhook entry


def process_webhook(provider_name: str, body: bytes, headers: Mapping[str, str],
                    query: Mapping[str, str] | None = None) -> dict:
    """Validate + normalize + process. Raises InvalidWebhookError on a bad signature."""
    provider = get_voice_provider(provider_name, get_settings())
    events = provider.handle_webhook(body, headers, query or {})
    results = [process_event(ev) for ev in events]
    if not results:
        return {"status": "ignored", "events": 0}
    if any(r == WebhookProcessingStatus.PROCESSED for r in results):
        status = "processed"
    elif all(r == WebhookProcessingStatus.DUPLICATE for r in results):
        status = "duplicate"
    elif any(r == WebhookProcessingStatus.FAILED for r in results):
        status = "failed"
    else:
        status = "ignored"
    return {"status": status, "events": len(results)}


def process_event(ev: NormalizedEvent) -> WebhookProcessingStatus:
    db = SessionLocal()
    try:
        rec = WebhookEvent(provider=ev.provider, event_id=ev.event_id[:200], event_type=ev.event_type.value,
                           provider_call_id=ev.provider_call_id, processing_status=WebhookProcessingStatus.RECEIVED,
                           received_at=utcnow())
        db.add(rec)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return WebhookProcessingStatus.DUPLICATE
        try:
            call = db.scalar(select(Call).where(Call.provider_call_id == ev.provider_call_id))
            if call is None:
                # Possibly arrived before we stored provider_call_id: drop the dedupe row so a provider retry works.
                db.delete(rec)
                db.commit()
                log.warning("webhook for unknown call %s (%s)", ev.provider_call_id, ev.event_type.value)
                return WebhookProcessingStatus.IGNORED
            apply_event(db, call, ev)
            rec.processing_status = WebhookProcessingStatus.PROCESSED
            rec.processed_at = utcnow()
            db.commit()
            return WebhookProcessingStatus.PROCESSED
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            log.exception("webhook event %s failed", ev.event_id)
            rec = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == ev.provider,
                                                       WebhookEvent.event_id == ev.event_id[:200]))
            if rec:
                rec.processing_status = WebhookProcessingStatus.FAILED
                rec.error = f"{type(exc).__name__}: {str(exc)[:500]}"
                rec.processed_at = utcnow()
                db.commit()
            return WebhookProcessingStatus.FAILED
    finally:
        db.close()


# --------------------------------------------------------------------------- state machine


def apply_event(db: Session, call: Call, ev: NormalizedEvent) -> None:
    settings = get_settings()
    if call.last_event_at is None or ev.occurred_at > call.last_event_at:
        call.last_event_at = ev.occurred_at
    if ev.status is not None and not call.call_status.is_terminal:
        if CALL_STATUS_RANK[ev.status] > CALL_STATUS_RANK[call.call_status]:
            call.call_status = ev.status
    if ev.event_type == EventType.CALL_ANSWERED and call.started_at is None:
        call.started_at = ev.started_at or ev.occurred_at
    elif ev.started_at and call.started_at is None:
        call.started_at = ev.started_at
    if ev.status is not None and ev.status.is_terminal:
        call.ended_at = call.ended_at or ev.ended_at or ev.occurred_at
        call.end_reason = call.end_reason or ev.end_reason
        if ev.failure_reason:
            call.failure_reason = ev.failure_reason[:255]
        if ev.recoverable is not None:
            call.recoverable = ev.recoverable
    if ev.duration_seconds is not None:
        call.call_duration = ev.duration_seconds
    if ev.cost_usd is not None:
        call.provider_cost_usd = ev.cost_usd
    if ev.recording_url and settings.RECORDING_ENABLED:
        call.recording_url = ev.recording_url
    if ev.language_detected:
        call.language_detected = ev.language_detected
    if ev.end_reason == "voicemail":
        call.end_reason = "voicemail"
    if ev.transcript:
        qualify_call(db, call, ev.transcript, provider_summary=ev.summary)
    if call.call_status.is_terminal:
        finalize_call(db, call)


# --------------------------------------------------------------------------- qualification


def _transcript_hash(turns: list[TranscriptTurn]) -> str:
    return hashlib.sha256(json.dumps([t.model_dump() for t in turns], sort_keys=True).encode()).hexdigest()


def _default_consult_time(now: datetime, tz_name: str) -> datetime:
    tz = ZoneInfo(tz_name)
    d = now.astimezone(tz).date() + timedelta(days=1)
    while d.weekday() == 6:
        d += timedelta(days=1)
    return datetime.combine(d, time(10, 0), tzinfo=tz)


def qualify_call(db: Session, call: Call, turns: list[TranscriptTurn], provider_summary: str | None = None) -> None:
    settings = get_settings()
    h = _transcript_hash(turns)
    if db.scalar(select(LeadQualification.id).where(LeadQualification.call_id == call.id,
                                                    LeadQualification.transcript_hash == h)):
        return  # same transcript re-delivered
    lead = call.lead
    tz_name = call.campaign.timezone if call.campaign else settings.CALLING_TIMEZONE
    call.transcript = [t.model_dump() for t in turns]
    ref = call.started_at or utcnow()
    x: ExtractionResult = extract(turns, settings=settings, reference_time=ref, language_hint=call.language_detected,
                                  customer_name=lead.full_name, tz_name=tz_name)
    rules = app_settings.get_scoring_rules(db)
    sc = score_lead(x, rules)
    status_for_outcome = call.call_status if call.call_status.is_terminal else CallStatus.COMPLETED
    x.call_outcome = determine_outcome(x, status_for_outcome, call.end_reason)
    data = x.model_dump(mode="json")
    data["lead_score"] = sc.score
    data["lead_category"] = sc.category.value
    if provider_summary:
        data["provider_summary"] = provider_summary
    db.add(LeadQualification(lead_id=lead.id, call_id=call.id, extracted_data=data, confidence_score=x.confidence,
                             lead_score=sc.score, lead_category=sc.category, score_breakdown=sc.breakdown,
                             extraction_method=x.extraction_method, transcript_hash=h))
    call.summary = x.summary
    call.language_detected = x.language or call.language_detected
    call.call_outcome = x.call_outcome

    # --- update lead with confirmed (non-null) values only
    if x.mortgage_status != MortgageStatus.UNKNOWN:
        lead.mortgage_status = x.mortgage_status
    for src, dst in (("mortgage_bank", "mortgage_bank"), ("mortgage_duration_years", "mortgage_duration"),
                     ("remaining_tenure_years", "remaining_tenure"), ("monthly_installment", "monthly_installment"),
                     ("outstanding_balance", "outstanding_balance"), ("interest_rate", "interest_rate")):
        v = getattr(x, src)
        if v is not None:
            setattr(lead, dst, v)
    if x.interest_type != InterestType.UNKNOWN:
        lead.interest_type = x.interest_type
    if x.customer_interest != CustomerInterest.UNKNOWN:
        lead.customer_interest = x.customer_interest
    meaningful = x.mortgage_status != MortgageStatus.UNKNOWN or x.customer_interest != CustomerInterest.UNKNOWN
    if meaningful or lead.lead_category == LeadCategory.UNSCORED:
        if meaningful:
            lead.lead_score = sc.score
            lead.lead_category = sc.category
    if x.follow_up_consent is not None:
        lead.follow_up_consent = x.follow_up_consent
    if x.preferred_callback_time is not None:
        lead.preferred_callback_time = x.preferred_callback_time
    if lead.language_preference == "auto" and x.language:
        lead.language_preference = x.language
    lead.last_call_at = call.started_at or call.created_at
    lead.last_call_outcome = x.call_outcome

    # --- compliance & follow-ups
    if x.do_not_contact:
        add_to_dnc(db, lead, lead.phone_number, reason="Customer requested no further contact during AI call",
                   source=f"ai_call:{call.id}", call_id=call.id)
        return
    wants_consult = bool(x.follow_up_consent) and (x.customer_interest in POSITIVE or x.wants_human)
    if wants_consult:
        record_consent(db, lead, ConsentType.FOLLOW_UP_CONTACT, ConsentStatus.GRANTED,
                       f"Verbal consent during AI call #{call.id} (transcript on file)", call_id=call.id)
        existing = db.scalar(select(Callback.id).where(
            Callback.lead_id == lead.id, Callback.callback_type == CallbackType.HUMAN_CONSULTATION.value,
            Callback.callback_status == CallbackStatus.SCHEDULED.value))
        if not existing:
            when = x.preferred_callback_time or _default_consult_time(utcnow(), tz_name)
            db.add(Callback(lead_id=lead.id, call_id=call.id, campaign_id=call.campaign_id, scheduled_at=when,
                            callback_type=CallbackType.HUMAN_CONSULTATION,
                            notes=("Customer asked for a human consultant. " if x.wants_human else "") +
                                  f"Interest: {x.customer_interest.value}. Score {sc.score} ({sc.category.value}).",
                            assigned_agent_id=lead.assigned_agent_id))
    elif x.callback_requested:
        when = x.preferred_callback_time or _default_consult_time(utcnow(), tz_name)
        if call.campaign:
            c = call.campaign
            when = clamp_into_window(when, c.timezone, c.calling_start_time, c.calling_end_time, c.calling_days)
        exists = db.scalar(select(Callback.id).where(
            Callback.lead_id == lead.id, Callback.callback_type == CallbackType.AI_RECALL.value,
            Callback.callback_status == CallbackStatus.SCHEDULED.value))
        if not exists:
            db.add(Callback(lead_id=lead.id, call_id=call.id, campaign_id=call.campaign_id, scheduled_at=when,
                            callback_type=CallbackType.AI_RECALL, notes="Customer was busy and asked to be called back."))
        lead.preferred_callback_time = when
    db.flush()


# --------------------------------------------------------------------------- finalize + dispositions


def finalize_call(db: Session, call: Call) -> None:
    settings = get_settings()
    if call.call_duration is None and call.started_at and call.ended_at:
        call.call_duration = max(0, int((call.ended_at - call.started_at).total_seconds()))
    if call.provider_cost_usd is not None:
        call.estimated_cost_usd = call.provider_cost_usd
    elif call.call_duration:
        call.estimated_cost_usd = round(call.call_duration / 60 * settings.ESTIMATED_COST_PER_MINUTE_USD, 4)
    else:
        call.estimated_cost_usd = 0.0
    if call.disposition_applied:
        return
    has_conversation = call.call_status == CallStatus.COMPLETED and call.end_reason != "voicemail"
    if has_conversation and call.transcript is None:
        return  # wait for transcript (stale sweeper finalizes if it never arrives)
    if call.call_outcome == CallOutcome.PENDING or not has_conversation:
        call.call_outcome = determine_outcome(None, call.call_status, call.end_reason) if not has_conversation \
            else CallOutcome.INCOMPLETE
    lead = call.lead
    lead.last_call_at = call.started_at or call.created_at
    lead.last_call_outcome = call.call_outcome
    apply_disposition(db, call)
    call.disposition_applied = True
    db.flush()


def apply_disposition(db: Session, call: Call) -> None:
    if not call.campaign_lead_id:
        return
    cl = db.get(CampaignLead, call.campaign_lead_id)
    if cl is None or cl.status == CampaignLeadStatus.EXCLUDED:
        return
    campaign = cl.campaign
    lead = cl.lead
    now = utcnow()
    cl.last_outcome = call.call_outcome
    cl.last_call_id = call.id
    max_attempts = campaign.max_retries + 1

    def window(dt: datetime) -> datetime:
        return clamp_into_window(dt, campaign.timezone, campaign.calling_start_time, campaign.calling_end_time,
                                 campaign.calling_days)

    def retry(minutes: int) -> None:
        if cl.attempts < max_attempts:
            cl.status = CampaignLeadStatus.RETRY_SCHEDULED
            cl.next_attempt_at = window(now + timedelta(minutes=max(1, minutes)))
        else:
            cl.status = CampaignLeadStatus.DONE
            cl.next_attempt_at = None

    o = call.call_outcome
    if lead.do_not_contact or o == CallOutcome.DO_NOT_CONTACT:
        cl.status = CampaignLeadStatus.EXCLUDED
        cl.excluded_reason = "do_not_contact"
        cl.next_attempt_at = None
    elif o in (CallOutcome.NO_ANSWER, CallOutcome.VOICEMAIL, CallOutcome.INCOMPLETE):
        retry(campaign.retry_interval_minutes)
    elif o == CallOutcome.BUSY:
        retry(campaign.retry_interval_minutes // 2)
    elif o == CallOutcome.FAILED:
        if call.recoverable:
            retry(campaign.retry_interval_minutes)
        else:
            cl.status = CampaignLeadStatus.DONE
            cl.next_attempt_at = None
    elif o == CallOutcome.CALLBACK_REQUESTED:
        if cl.attempts < max_attempts + 2:  # callbacks may exceed retry count slightly, never unbounded
            cl.status = CampaignLeadStatus.CALLBACK_SCHEDULED
            cl.next_attempt_at = window(lead.preferred_callback_time or now + timedelta(days=1))
            cl.priority = max(cl.priority, 10)
        else:
            cl.status = CampaignLeadStatus.DONE
    else:
        cl.status = CampaignLeadStatus.DONE
        cl.next_attempt_at = None


def sweep_stale_calls(db: Session, now: datetime | None = None, stale_minutes: int = 15) -> int:
    """Finalize answered calls whose transcript never arrived; fail calls stuck before answer."""
    now = now or utcnow()
    n = 0
    stuck = db.scalars(select(Call).where(Call.disposition_applied.is_(False))).all()
    for call in stuck:
        ref = call.last_event_at or call.created_at
        if ref is None or now - ref < timedelta(minutes=stale_minutes):
            continue
        if call.call_status == CallStatus.COMPLETED and call.transcript is None:
            call.call_outcome = CallOutcome.INCOMPLETE
            call.transcript = []
            finalize_call(db, call)
            n += 1
        elif not call.call_status.is_terminal and now - ref > timedelta(minutes=60):
            call.call_status = CallStatus.FAILED
            call.failure_reason = "no provider events received (timed out)"
            call.recoverable = True
            call.ended_at = now
            finalize_call(db, call)
            n += 1
    return n

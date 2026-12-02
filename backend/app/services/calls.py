"""Call creation and initiation (provider-agnostic)."""
from __future__ import annotations

import logging
import time

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import mask_phone
from app.core.timeutil import utcnow
from app.db.session import session_scope
from app.domain.enums import (
    CALL_STATUS_RANK,
    CallbackStatus,
    CallbackType,
    CallOutcome,
    CallStatus,
    CampaignLeadStatus,
    ContactEligibility,
    LanguageMode,
)
from app.models import Call, Callback, Campaign, CampaignLead, Lead
from app.services import app_settings
from app.services.compliance import refresh_eligibility
from app.voice.base import OutboundCallRequest, VoiceProviderError
from app.voice.factory import get_voice_provider

log = logging.getLogger(__name__)

ACTIVE_STATUSES = [CallStatus.QUEUED, CallStatus.INITIATED, CallStatus.RINGING, CallStatus.IN_PROGRESS]
ACTIVE_STATUS_VALUES = [s.value for s in ACTIVE_STATUSES]


class CallError(Exception):
    """Business-rule violation when creating/controlling calls (maps to HTTP 409)."""


def has_active_call(db: Session, lead_id: int) -> bool:
    return db.scalar(
        select(func.count(Call.id)).where(Call.lead_id == lead_id, Call.call_status.in_(ACTIVE_STATUS_VALUES))
    ) > 0


def create_call(
    db: Session, lead: Lead, campaign: Campaign | None, campaign_lead: CampaignLead | None, *, is_callback: bool = False,
    provider: str | None = None,
) -> Call:
    settings = get_settings()
    prev = db.scalar(select(func.count(Call.id)).where(
        Call.lead_id == lead.id, Call.campaign_id == (campaign.id if campaign else None))) or 0
    call = Call(
        lead_id=lead.id,
        campaign_id=campaign.id if campaign else None,
        campaign_lead_id=campaign_lead.id if campaign_lead else None,
        provider=provider or (campaign.provider if campaign else settings.VOICE_PROVIDER),
        call_status=CallStatus.QUEUED,
        call_outcome=CallOutcome.PENDING,
        attempt_number=prev + 1,
        is_callback=is_callback,
        created_at=utcnow(),
    )
    db.add(call)
    db.flush()
    if campaign_lead is not None:
        campaign_lead.status = CampaignLeadStatus.IN_PROGRESS
        campaign_lead.attempts = (campaign_lead.attempts or 0) + 1
        campaign_lead.last_call_id = call.id
        campaign_lead.next_attempt_at = None
    if is_callback:
        db.execute(
            update(Callback)
            .where(Callback.lead_id == lead.id, Callback.callback_type == CallbackType.AI_RECALL.value,
                   Callback.callback_status == CallbackStatus.SCHEDULED.value)
            .values(callback_status=CallbackStatus.COMPLETED.value, completed_at=utcnow())
        )
    return call


def build_request(db: Session, call: Call) -> OutboundCallRequest:
    general = app_settings.get_general(db)
    lead = call.lead
    mode = call.campaign.language_mode if call.campaign else LanguageMode.AUTO
    if mode == LanguageMode.AUTO and lead.language_preference in ("id", "en"):
        mode = LanguageMode(lead.language_preference)
    meta: dict = {}
    if lead.attributes and lead.attributes.get("mock_scenario"):
        meta["mock_scenario"] = lead.attributes["mock_scenario"]
    return OutboundCallRequest(
        call_id=call.id, lead_id=lead.id, campaign_id=call.campaign_id, phone_number=lead.phone_number,
        customer_name=lead.full_name, language_mode=mode, company_name=general["company_name"],
        agent_name=general["agent_name"], metadata=meta,
    )


def _fail(db: Session, call: Call, reason: str, recoverable: bool) -> None:
    from app.services.pipeline import finalize_call

    call.call_status = CallStatus.FAILED
    call.failure_reason = reason[:255]
    call.recoverable = recoverable
    call.end_reason = "error"
    call.ended_at = utcnow()
    finalize_call(db, call)


def initiate_call(call_id: int, *, inline: bool = False) -> None:
    """Dial via the provider. Re-checks eligibility at dial time (consent/DNC may have changed)."""
    settings = get_settings()
    simulate = False
    with session_scope() as db:
        call = db.get(Call, call_id)
        if call is None or call.call_status != CallStatus.QUEUED:
            return
        lead = call.lead
        if refresh_eligibility(db, lead) != ContactEligibility.ELIGIBLE:
            call.call_status = CallStatus.CANCELED
            call.failure_reason = f"not eligible at dial time ({lead.contact_eligibility_status.value})"
            call.recoverable = False
            call.ended_at = utcnow()
            call.call_outcome = CallOutcome.DO_NOT_CONTACT if lead.do_not_contact else CallOutcome.FAILED
            call.disposition_applied = True
            if call.campaign_lead_id:
                cl = db.get(CampaignLead, call.campaign_lead_id)
                if cl:
                    cl.status = CampaignLeadStatus.EXCLUDED
                    cl.excluded_reason = lead.contact_eligibility_status.value.lower()
            return
        try:
            provider = get_voice_provider(call.provider, settings)
            req = build_request(db, call)
            result = provider.create_outbound_call(req)
        except VoiceProviderError as exc:
            log.warning("call %s failed to initiate (%s): %s", call.id, mask_phone(lead.phone_number), exc)
            _fail(db, call, str(exc), exc.recoverable)
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("call %s unexpected initiation error", call.id)
            _fail(db, call, f"internal error: {type(exc).__name__}", True)
            return
        call.provider_call_id = result.provider_call_id
        if CALL_STATUS_RANK[result.status] > CALL_STATUS_RANK[call.call_status]:
            call.call_status = result.status
        call.meta = {**(call.meta or {}), "provider_raw": result.raw}
        simulate = not provider.is_real
    if simulate:
        if inline:
            simulate_mock_call(call_id, delay=0)
        else:
            from app.workers.dispatch import dispatch

            dispatch("simulate_mock_call", call_id)


def simulate_mock_call(call_id: int, delay: float | None = None) -> None:
    """Drive a mock call through the *real* signed-webhook processing path."""
    from app.services.pipeline import process_webhook
    from app.voice.mock import MockProvider

    settings = get_settings()
    if delay is None:
        delay = 0.0 if settings.TASK_BACKEND == "sync" else settings.MOCK_EVENT_DELAY_SECONDS
    with session_scope() as db:
        call = db.get(Call, call_id)
        if call is None or not call.provider_call_id or call.provider != "mock":
            return
        req = build_request(db, call)
        pcid = call.provider_call_id
    provider = MockProvider(settings)
    for ev in provider.simulate_call(pcid, req):
        if delay:
            time.sleep(delay)
        body, headers = provider.build_signed_webhook(ev)
        process_webhook("mock", body, headers)


def end_call(db: Session, call: Call) -> Call:
    from app.services.pipeline import finalize_call

    if call.call_status.is_terminal:
        raise CallError("call already ended")
    if call.provider_call_id:
        provider = get_voice_provider(call.provider, get_settings())
        try:
            provider.end_call(call.provider_call_id)
        except VoiceProviderError as exc:
            raise CallError(str(exc)) from exc
    call.call_status = CallStatus.CANCELED
    call.end_reason = "agent_hangup"
    call.failure_reason = "ended by operator"
    call.recoverable = False
    call.ended_at = utcnow()
    finalize_call(db, call)
    return call

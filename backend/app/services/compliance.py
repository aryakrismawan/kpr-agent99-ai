"""Contact eligibility, consent records and the Do-Not-Contact suppression list."""
from __future__ import annotations

import logging

import phonenumbers
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import mask_phone
from app.core.timeutil import utcnow
from app.domain.enums import (
    CallbackStatus,
    CallbackType,
    CampaignLeadStatus,
    ConsentStatus,
    ConsentType,
    ContactEligibility,
)
from app.models import Callback, CampaignLead, ConsentRecord, DoNotContact, Lead

log = logging.getLogger(__name__)


def normalize_phone(raw: str | None, default_region: str = "ID") -> str | None:
    """Return E.164 (+62...) for a valid number, else None."""
    if not raw:
        return None
    cleaned = str(raw).strip()
    if cleaned.startswith("62") and not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    try:
        num = phonenumbers.parse(cleaned, default_region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def is_dnc(db: Session, phone: str) -> bool:
    return db.scalar(select(DoNotContact.id).where(DoNotContact.phone_number == phone)) is not None


def active_consent(db: Session, lead_id: int, consent_type: ConsentType) -> ConsentRecord | None:
    """Most recent record of a type; returns it only if GRANTED and not revoked."""
    rec = db.scalars(
        select(ConsentRecord)
        .where(ConsentRecord.lead_id == lead_id, ConsentRecord.consent_type == consent_type)
        .order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc())
        .limit(1)
    ).first()
    if rec and rec.consent_status == ConsentStatus.GRANTED and rec.revoked_at is None:
        return rec
    return None


def evaluate_eligibility(db: Session, lead: Lead) -> ContactEligibility:
    if not normalize_phone(lead.phone_number):
        return ContactEligibility.INVALID_NUMBER
    if lead.do_not_contact or is_dnc(db, lead.phone_number):
        return ContactEligibility.DO_NOT_CONTACT
    if lead.id is None or not active_consent(db, lead.id, ConsentType.TELEMARKETING_CALL):
        return ContactEligibility.PENDING_CONSENT
    if get_settings().REQUIRE_AI_CALL_CONSENT and not active_consent(db, lead.id, ConsentType.AI_CALL):
        return ContactEligibility.PENDING_CONSENT
    return ContactEligibility.ELIGIBLE


def refresh_eligibility(db: Session, lead: Lead) -> ContactEligibility:
    db.flush()
    status = evaluate_eligibility(db, lead)
    lead.contact_eligibility_status = status
    if status == ContactEligibility.DO_NOT_CONTACT:
        lead.do_not_contact = True
    return status


def record_consent(
    db: Session,
    lead: Lead,
    consent_type: ConsentType,
    consent_status: ConsentStatus,
    consent_source: str,
    *,
    user_id: int | None = None,
    call_id: int | None = None,
) -> ConsentRecord:
    if not consent_source or not consent_source.strip():
        raise ValueError("consent_source is required (documented lawful basis)")
    now = utcnow()
    if consent_status in (ConsentStatus.REVOKED, ConsentStatus.NONE):
        db.execute(
            update(ConsentRecord)
            .where(ConsentRecord.lead_id == lead.id, ConsentRecord.consent_type == consent_type,
                   ConsentRecord.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    rec = ConsentRecord(lead_id=lead.id, consent_type=consent_type, consent_status=consent_status,
                        consent_source=consent_source.strip()[:255], recorded_by_id=user_id, call_id=call_id,
                        recorded_at=now, revoked_at=now if consent_status == ConsentStatus.REVOKED else None)
    db.add(rec)
    db.flush()
    refresh_eligibility(db, lead)
    return rec


def add_to_dnc(db: Session, lead: Lead | None, phone: str, reason: str, source: str,
               *, user_id: int | None = None, call_id: int | None = None) -> None:
    """Immediate, global suppression. Idempotent."""
    now = utcnow()
    if not is_dnc(db, phone):
        db.add(DoNotContact(phone_number=phone, reason=reason[:255], source=source[:60]))
        db.flush()
        log.info("DNC added for %s (source=%s)", mask_phone(phone), source)
    leads = [lead] if lead else list(db.scalars(select(Lead).where(Lead.phone_number == phone)))
    for ld in leads:
        if ld is None:
            continue
        ld.do_not_contact = True
        ld.contact_eligibility_status = ContactEligibility.DO_NOT_CONTACT
        for ct in (ConsentType.TELEMARKETING_CALL, ConsentType.AI_CALL):
            if active_consent(db, ld.id, ct):
                db.add(ConsentRecord(lead_id=ld.id, consent_type=ct, consent_status=ConsentStatus.REVOKED,
                                     consent_source=f"do-not-contact: {source}"[:255], recorded_by_id=user_id,
                                     call_id=call_id, recorded_at=now, revoked_at=now))
        db.execute(
            update(ConsentRecord)
            .where(ConsentRecord.lead_id == ld.id, ConsentRecord.revoked_at.is_(None),
                   ConsentRecord.consent_type.in_([ConsentType.TELEMARKETING_CALL.value, ConsentType.AI_CALL.value]))
            .values(revoked_at=now)
        )
        db.execute(
            update(CampaignLead)
            .where(CampaignLead.lead_id == ld.id, CampaignLead.status != CampaignLeadStatus.DONE.value)
            .values(status=CampaignLeadStatus.EXCLUDED.value, excluded_reason="do_not_contact", next_attempt_at=None)
        )
        db.execute(
            update(Callback)
            .where(Callback.lead_id == ld.id, Callback.callback_status == CallbackStatus.SCHEDULED.value,
                   Callback.callback_type == CallbackType.AI_RECALL.value)
            .values(callback_status=CallbackStatus.CANCELED.value, notes="Canceled: customer opted out")
        )
    db.flush()

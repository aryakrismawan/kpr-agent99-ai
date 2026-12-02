"""ORM -> API dicts (docs/API_CONTRACT.md §6). Applies PII masking by role."""
from __future__ import annotations

from typing import Any

from app.core.logging import mask_phone
from app.domain.enums import UserRole
from app.models import Call, Callback, ConsentRecord, Lead, LeadNote, LeadQualification, User


def _v(e: Any) -> Any:
    return e.value if hasattr(e, "value") else e


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": _v(u.role), "is_active": u.is_active,
            "created_at": u.created_at}


def can_see_phone(user: User | None) -> bool:
    return user is not None and user.role != UserRole.VIEWER


def lead_out(lead: Lead, user: User | None) -> dict:
    return {
        "id": lead.id,
        "full_name": lead.full_name,
        "phone_masked": mask_phone(lead.phone_number),
        "phone_number": lead.phone_number if can_see_phone(user) else None,
        "language_preference": lead.language_preference,
        "mortgage_status": _v(lead.mortgage_status),
        "mortgage_bank": lead.mortgage_bank,
        "mortgage_duration": lead.mortgage_duration,
        "remaining_tenure": lead.remaining_tenure,
        "outstanding_balance": lead.outstanding_balance,
        "monthly_installment": lead.monthly_installment,
        "interest_rate": lead.interest_rate,
        "interest_type": _v(lead.interest_type),
        "customer_interest": _v(lead.customer_interest),
        "lead_score": lead.lead_score,
        "lead_category": _v(lead.lead_category),
        "follow_up_consent": lead.follow_up_consent,
        "preferred_callback_time": lead.preferred_callback_time,
        "do_not_contact": lead.do_not_contact,
        "contact_eligibility_status": _v(lead.contact_eligibility_status),
        "follow_up_status": _v(lead.follow_up_status),
        "assigned_agent_id": lead.assigned_agent_id,
        "assigned_agent_name": lead.assigned_agent.name if lead.assigned_agent else None,
        "last_call_at": lead.last_call_at,
        "last_call_outcome": _v(lead.last_call_outcome),
        "source": lead.source,
        "mock_scenario": (lead.attributes or {}).get("mock_scenario"),
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
    }


def call_out(c: Call) -> dict:
    return {
        "id": c.id,
        "lead_id": c.lead_id,
        "lead_name": c.lead.full_name if c.lead else None,
        "phone_masked": mask_phone(c.lead.phone_number) if c.lead else None,
        "campaign_id": c.campaign_id,
        "campaign_name": c.campaign.campaign_name if c.campaign else None,
        "provider": c.provider,
        "provider_call_id": c.provider_call_id,
        "call_status": _v(c.call_status),
        "call_outcome": _v(c.call_outcome),
        "language_detected": c.language_detected,
        "call_duration": c.call_duration,
        "summary": c.summary,
        "attempt_number": c.attempt_number,
        "is_callback": c.is_callback,
        "end_reason": c.end_reason,
        "failure_reason": c.failure_reason,
        "estimated_cost_usd": c.estimated_cost_usd,
        "has_recording": bool(c.recording_url),
        "started_at": c.started_at,
        "ended_at": c.ended_at,
        "created_at": c.created_at,
    }


def qualification_out(q: LeadQualification) -> dict:
    return {"id": q.id, "lead_id": q.lead_id, "call_id": q.call_id, "extracted_data": q.extracted_data,
            "confidence_score": q.confidence_score, "lead_score": q.lead_score, "lead_category": _v(q.lead_category),
            "score_breakdown": q.score_breakdown, "extraction_method": q.extraction_method, "created_at": q.created_at}


def callback_out(cb: Callback) -> dict:
    return {
        "id": cb.id, "lead_id": cb.lead_id, "lead_name": cb.lead.full_name if cb.lead else None,
        "call_id": cb.call_id, "campaign_id": cb.campaign_id,
        "assigned_agent_id": cb.assigned_agent_id,
        "assigned_agent_name": cb.assigned_agent.name if cb.assigned_agent else None,
        "scheduled_at": cb.scheduled_at, "callback_type": _v(cb.callback_type),
        "callback_status": _v(cb.callback_status), "notes": cb.notes, "completed_at": cb.completed_at,
        "created_at": cb.created_at,
    }


def consent_out(c: ConsentRecord) -> dict:
    return {"id": c.id, "lead_id": c.lead_id, "consent_type": _v(c.consent_type), "consent_status": _v(c.consent_status),
            "consent_source": c.consent_source, "call_id": c.call_id, "recorded_at": c.recorded_at,
            "revoked_at": c.revoked_at}


def note_out(n: LeadNote) -> dict:
    return {"id": n.id, "lead_id": n.lead_id, "author_name": n.author.name if n.author else "System", "text": n.text,
            "created_at": n.created_at}

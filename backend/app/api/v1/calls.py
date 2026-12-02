from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import ALL_ROLES, MANAGERS, require_roles
from app.core.timeutil import in_calling_window, utcnow
from app.db.session import get_db
from app.domain.enums import ContactEligibility, UserRole
from app.models import Call, Campaign, CampaignLead, Lead, LeadQualification, User
from app.schemas.requests import CallCreate
from app.services import app_settings
from app.services.calls import CallError, create_call, end_call, has_active_call
from app.services.compliance import refresh_eligibility
from app.services.leads import paginate
from app.services.scheduler import attempts_today
from app.services.serializers import call_out
from app.workers.dispatch import dispatch

router = APIRouter()


@router.get("/calls")
def list_calls(
    campaign_id: int | None = None, lead_id: int | None = None, call_status: str | None = None,
    call_outcome: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
    q: str | None = None, language: str | None = None, page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES)),
) -> dict:
    query = select(Call)
    if campaign_id:
        query = query.where(Call.campaign_id == campaign_id)
    if lead_id:
        query = query.where(Call.lead_id == lead_id)
    if call_status:
        query = query.where(Call.call_status.in_(call_status.split(",")))
    if call_outcome:
        query = query.where(Call.call_outcome.in_(call_outcome.split(",")))
    if language:
        query = query.where(Call.language_detected == language)
    if date_from:
        query = query.where(Call.created_at >= date_from)
    if date_to:
        query = query.where(Call.created_at <= date_to)
    if q:
        query = query.join(Lead, Lead.id == Call.lead_id).where(
            or_(func.lower(Lead.full_name).like(f"%{q.lower()}%"), func.lower(func.coalesce(Call.summary, "")).like(f"%{q.lower()}%")))
    query = query.order_by(Call.created_at.desc(), Call.id.desc())
    items, total = paginate(db, query, page, page_size)
    return {"items": [call_out(c) for c in items], "total": total, "page": page, "page_size": page_size}


@router.get("/calls/{call_id}")
def get_call(call_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    c = db.get(Call, call_id)
    if c is None:
        raise HTTPException(404, "Call not found")
    out = call_out(c)
    q = db.scalars(select(LeadQualification).where(LeadQualification.call_id == c.id)
                   .order_by(LeadQualification.id.desc())).first()
    out["transcript"] = c.transcript
    out["extracted_data"] = q.extracted_data if q else None
    out["confidence_score"] = q.confidence_score if q else None
    out["score_breakdown"] = q.score_breakdown if q else None
    out["recording_url"] = c.recording_url if (user.role in (UserRole.ADMIN, UserRole.SUPERVISOR)
                                               and get_settings().RECORDING_ENABLED) else None
    return out


def _start_call(db: Session, lead: Lead, campaign: Campaign | None, ignore_window: bool, user: User) -> Call:
    if refresh_eligibility(db, lead) != ContactEligibility.ELIGIBLE:
        raise HTTPException(409, f"Lead is not eligible for contact ({lead.contact_eligibility_status.value})")
    if has_active_call(db, lead.id):
        raise HTTPException(409, "Lead already has an active call")
    s = get_settings()
    general = app_settings.get_general(db)["defaults"]
    tz = campaign.timezone if campaign else general["calling_timezone"]
    start = campaign.calling_start_time if campaign else general["calling_start_time"]
    end = campaign.calling_end_time if campaign else general["calling_end_time"]
    days = campaign.calling_days if campaign else general["calling_days"]
    provider = campaign.provider if campaign else s.VOICE_PROVIDER
    is_mock = provider == "mock"
    if not in_calling_window(utcnow(), tz, start, end, days) and not (ignore_window and is_mock):
        raise HTTPException(409, f"Outside the permitted calling window ({start}–{end} {tz})")
    if campaign and attempts_today(db, campaign, utcnow()) >= campaign.daily_call_limit:
        raise HTTPException(409, "Daily call limit reached for this campaign")
    cl = None
    if campaign:
        cl = db.scalar(select(CampaignLead).where(CampaignLead.campaign_id == campaign.id, CampaignLead.lead_id == lead.id))
    call = create_call(db, lead, campaign, cl, provider=provider)
    app_settings.audit(db, user.id, "manual_call", "call", call.id, {"lead_id": lead.id})
    return call


@router.post("/calls", status_code=201)
def manual_call(body: CallCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    lead = db.get(Lead, body.lead_id)
    if lead is None:
        raise HTTPException(404, "Lead not found")
    campaign = db.get(Campaign, body.campaign_id) if body.campaign_id else None
    if body.campaign_id and campaign is None:
        raise HTTPException(404, "Campaign not found")
    call = _start_call(db, lead, campaign, body.ignore_window, user)
    db.commit()
    dispatch("initiate_call", call.id)
    db.refresh(call)
    return call_out(call)


@router.post("/calls/{call_id}/end")
def end(call_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    c = db.get(Call, call_id)
    if c is None:
        raise HTTPException(404, "Call not found")
    try:
        end_call(db, c)
    except CallError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    app_settings.audit(db, user.id, "end_call", "call", c.id)
    db.commit()
    return call_out(c)


@router.post("/calls/{call_id}/retry", status_code=201)
def retry(call_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    c = db.get(Call, call_id)
    if c is None:
        raise HTTPException(404, "Call not found")
    if not c.call_status.is_terminal:
        raise HTTPException(409, "Call is still in progress")
    if c.lead.do_not_contact:
        raise HTTPException(409, "Lead is on the Do Not Contact list")
    new = _start_call(db, c.lead, c.campaign, False, user)
    if c.campaign_lead_id and new.campaign_lead_id is None:
        new.campaign_lead_id = c.campaign_lead_id
    db.commit()
    dispatch("initiate_call", new.id)
    db.refresh(new)
    return call_out(new)


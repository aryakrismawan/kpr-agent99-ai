from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import ADMIN, ALL_ROLES, MANAGERS, STAFF, get_current_user, require_roles
from app.db.session import get_db
from app.domain.enums import ConsentStatus, LeadCategory, UserRole
from app.models import Call, Callback, ConsentRecord, Lead, LeadNote, LeadQualification, User
from app.schemas.requests import ConsentIn, DncIn, LeadCreate, LeadPatch, NoteIn
from app.services import leads as svc
from app.services.app_settings import audit
from app.services.compliance import add_to_dnc, record_consent
from app.services.serializers import call_out, callback_out, consent_out, lead_out, note_out, qualification_out

router = APIRouter()
MAX_CSV_BYTES = 5 * 1024 * 1024


def _filters(q, lead_category, customer_interest, mortgage_status, contact_eligibility_status, follow_up_status,
             assigned_agent_id, sort) -> dict:
    return {"q": q, "lead_category": lead_category, "customer_interest": customer_interest,
            "mortgage_status": mortgage_status, "contact_eligibility_status": contact_eligibility_status,
            "follow_up_status": follow_up_status, "assigned_agent_id": assigned_agent_id, "sort": sort}


def _get_lead(db: Session, lead_id: int) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(404, "Lead not found")
    return lead


def _sales_scope(user: User, lead: Lead) -> None:
    if user.role == UserRole.SALES_AGENT and lead.assigned_agent_id not in (None, user.id):
        raise HTTPException(403, "Lead is assigned to another agent")


@router.get("/leads")
def list_leads(
    q: str | None = None, lead_category: str | None = None, customer_interest: str | None = None,
    mortgage_status: str | None = None, contact_eligibility_status: str | None = None,
    follow_up_status: str | None = None, assigned_agent_id: int | None = None, sort: str = "-lead_score",
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES)),
) -> dict:
    query = svc.lead_query(_filters(q, lead_category, customer_interest, mortgage_status, contact_eligibility_status,
                                    follow_up_status, assigned_agent_id, sort))
    items, total = svc.paginate(db, query, page, page_size)
    return {"items": [lead_out(ld, user) for ld in items], "total": total, "page": page, "page_size": page_size}


@router.get("/leads/export")
def export_leads(
    q: str | None = None, lead_category: str | None = None, customer_interest: str | None = None,
    mortgage_status: str | None = None, contact_eligibility_status: str | None = None,
    follow_up_status: str | None = None, assigned_agent_id: int | None = None, sort: str = "-lead_score",
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
) -> Response:
    query = svc.lead_query(_filters(q, lead_category, customer_interest, mortgage_status, contact_eligibility_status,
                                    follow_up_status, assigned_agent_id, sort))
    leads = db.scalars(query).unique().all()
    audit(db, user.id, "export", "lead", None, {"count": len(leads)})
    db.commit()
    return Response(svc.export_csv(list(leads), include_phone=True), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="leads_export.csv"'})


@router.get("/leads/import-template")
def import_template(_: User = Depends(get_current_user)) -> Response:
    return Response(svc.import_template(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="leads_template.csv"'})


@router.post("/leads/import")
async def import_leads(file: UploadFile = File(...), db: Session = Depends(get_db),
                       user: User = Depends(require_roles(*MANAGERS))) -> dict:
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(413, "CSV too large (max 5 MB)")
    try:
        result = svc.import_csv(db, content, user)
    except svc.LeadError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc
    audit(db, user.id, "import", "lead", None, {k: result[k] for k in ("created", "duplicates", "invalid")})
    db.commit()
    return result


@router.post("/leads", status_code=201)
def create_lead(body: LeadCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    try:
        lead = svc.create_lead(db, body.model_dump(), user)
    except (svc.LeadError, ValueError) as exc:
        db.rollback()
        raise HTTPException(getattr(exc, "status_code", 422), str(exc)) from exc
    audit(db, user.id, "create", "lead", lead.id)
    db.commit()
    return lead_out(lead, user)


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    lead = _get_lead(db, lead_id)
    out = lead_out(lead, user)
    out["calls"] = [call_out(c) for c in db.scalars(select(Call).where(Call.lead_id == lead_id)
                                                    .order_by(Call.created_at.desc())).unique()]
    out["qualifications"] = [qualification_out(q) for q in db.scalars(
        select(LeadQualification).where(LeadQualification.lead_id == lead_id).order_by(LeadQualification.id.desc()))]
    out["callbacks"] = [callback_out(c) for c in db.scalars(
        select(Callback).where(Callback.lead_id == lead_id).order_by(Callback.scheduled_at.desc())).unique()]
    out["consents"] = [consent_out(c) for c in db.scalars(
        select(ConsentRecord).where(ConsentRecord.lead_id == lead_id).order_by(ConsentRecord.id.desc()))]
    out["notes"] = [note_out(n) for n in db.scalars(
        select(LeadNote).where(LeadNote.lead_id == lead_id).order_by(LeadNote.id.desc())).unique()]
    return out


@router.patch("/leads/{lead_id}")
def patch_lead(lead_id: int, body: LeadPatch, db: Session = Depends(get_db),
               user: User = Depends(require_roles(*STAFF))) -> dict:
    lead = _get_lead(db, lead_id)
    patch = body.model_dump(exclude_unset=True)
    if user.role == UserRole.SALES_AGENT:
        _sales_scope(user, lead)
        allowed = {"follow_up_status", "preferred_callback_time"}
        if set(patch) - allowed:
            raise HTTPException(403, "Sales agents may only update follow-up status and callback time")
    try:
        svc.update_lead(db, lead, patch)
    except svc.LeadError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc
    audit(db, user.id, "update", "lead", lead.id, {"fields": sorted(patch)})
    db.commit()
    return lead_out(lead, user)


@router.delete("/leads/{lead_id}", status_code=204)
def delete_lead(lead_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMIN))) -> Response:
    lead = _get_lead(db, lead_id)
    audit(db, user.id, "delete", "lead", lead.id)
    db.delete(lead)  # DNC entries are kept by phone number so suppression survives deletion
    db.commit()
    return Response(status_code=204)


@router.post("/leads/{lead_id}/consent", status_code=201)
def add_consent(lead_id: int, body: ConsentIn, db: Session = Depends(get_db),
                user: User = Depends(require_roles(*MANAGERS))) -> dict:
    lead = _get_lead(db, lead_id)
    if lead.do_not_contact and body.consent_status == ConsentStatus.GRANTED:
        raise HTTPException(409, "Lead is on the Do Not Contact list; consent cannot be re-granted here")
    rec = record_consent(db, lead, body.consent_type, body.consent_status, body.consent_source, user_id=user.id)
    audit(db, user.id, "consent", "lead", lead.id, {"type": body.consent_type.value, "status": body.consent_status.value})
    db.commit()
    return consent_out(rec)


@router.post("/leads/{lead_id}/do-not-contact")
def mark_dnc(lead_id: int, body: DncIn, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF))) -> dict:
    lead = _get_lead(db, lead_id)
    add_to_dnc(db, lead, lead.phone_number, body.reason, source=f"manual:user:{user.id}", user_id=user.id)
    audit(db, user.id, "do_not_contact", "lead", lead.id)
    db.commit()
    return lead_out(lead, user)


@router.post("/leads/{lead_id}/notes", status_code=201)
def add_note(lead_id: int, body: NoteIn, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF))) -> dict:
    lead = _get_lead(db, lead_id)
    _sales_scope(user, lead)
    note = LeadNote(lead_id=lead.id, author_id=user.id, text=body.text)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note_out(note)


@router.get("/qualified-leads")
def qualified_leads(
    lead_category: str | None = None, follow_up_status: str | None = None, assigned_agent_id: int | None = None,
    q: str | None = None, sort: str = "-lead_score", page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES)),
) -> dict:
    cats = lead_category or f"{LeadCategory.HOT.value},{LeadCategory.WARM.value}"
    cats = ",".join(c for c in cats.split(",") if c in (LeadCategory.HOT.value, LeadCategory.WARM.value)) or "HOT,WARM"
    query = svc.lead_query({"q": q, "lead_category": cats, "follow_up_status": follow_up_status,
                            "assigned_agent_id": assigned_agent_id, "sort": sort, "do_not_contact": False})
    items, total = svc.paginate(db, query, page, page_size)
    out = []
    for ld in items:
        d = lead_out(ld, user)
        nxt = db.scalars(select(Callback).where(Callback.lead_id == ld.id, Callback.callback_status == "SCHEDULED")
                         .order_by(Callback.scheduled_at)).first()
        d["next_callback"] = callback_out(nxt) if nxt else None
        out.append(d)
    return {"items": out, "total": total, "page": page, "page_size": page_size}

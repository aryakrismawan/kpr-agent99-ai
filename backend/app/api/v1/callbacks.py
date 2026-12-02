from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import ALL_ROLES, STAFF, require_roles
from app.core.timeutil import utcnow
from app.db.session import get_db
from app.domain.enums import CallbackStatus, CallbackType, FollowUpStatus, UserRole
from app.models import Callback, Lead, User
from app.schemas.requests import CallbackCreate, CallbackPatch
from app.services.app_settings import audit
from app.services.leads import paginate
from app.services.serializers import callback_out

router = APIRouter()


@router.get("/callbacks")
def list_callbacks(
    callback_status: str | None = None, callback_type: str | None = None, assigned_agent_id: int | None = None,
    lead_id: int | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES)),
) -> dict:
    q = select(Callback)
    if callback_status:
        q = q.where(Callback.callback_status.in_(callback_status.split(",")))
    if callback_type:
        q = q.where(Callback.callback_type.in_(callback_type.split(",")))
    if assigned_agent_id:
        q = q.where(Callback.assigned_agent_id == assigned_agent_id)
    if lead_id:
        q = q.where(Callback.lead_id == lead_id)
    items, total = paginate(db, q.order_by(Callback.scheduled_at.asc()), page, page_size)
    return {"items": [callback_out(c) for c in items], "total": total, "page": page, "page_size": page_size}


@router.post("/callbacks", status_code=201)
def create_callback(body: CallbackCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF))) -> dict:
    lead = db.get(Lead, body.lead_id)
    if lead is None:
        raise HTTPException(404, "Lead not found")
    if body.callback_type == CallbackType.AI_RECALL and lead.do_not_contact:
        raise HTTPException(409, "Lead is on the Do Not Contact list")
    if body.callback_type == CallbackType.HUMAN_CONSULTATION and lead.do_not_contact:
        raise HTTPException(409, "Lead is on the Do Not Contact list")
    if body.assigned_agent_id and db.get(User, body.assigned_agent_id) is None:
        raise HTTPException(422, "Assigned agent not found")
    cb = Callback(lead_id=lead.id, scheduled_at=body.scheduled_at, callback_type=body.callback_type,
                  assigned_agent_id=body.assigned_agent_id or (user.id if user.role == UserRole.SALES_AGENT else None),
                  notes=body.notes)
    db.add(cb)
    if body.callback_type == CallbackType.HUMAN_CONSULTATION and lead.follow_up_status in (
            FollowUpStatus.NEW, FollowUpStatus.ASSIGNED, FollowUpStatus.CONTACTED):
        lead.follow_up_status = FollowUpStatus.CONSULTATION_SCHEDULED
    db.flush()
    audit(db, user.id, "create", "callback", cb.id)
    db.commit()
    db.refresh(cb)
    return callback_out(cb)


@router.patch("/callbacks/{cb_id}")
def patch_callback(cb_id: int, body: CallbackPatch, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*STAFF))) -> dict:
    cb = db.get(Callback, cb_id)
    if cb is None:
        raise HTTPException(404, "Callback not found")
    if user.role == UserRole.SALES_AGENT and cb.assigned_agent_id not in (None, user.id):
        raise HTTPException(403, "Callback is assigned to another agent")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(cb, k, v)
    if body.callback_status == CallbackStatus.COMPLETED:
        cb.completed_at = utcnow()
        if cb.callback_type == CallbackType.HUMAN_CONSULTATION:
            cb.lead.follow_up_status = FollowUpStatus.CONSULTATION_DONE
    audit(db, user.id, "update", "callback", cb.id, {"fields": sorted(data)})
    db.commit()
    db.refresh(cb)
    return callback_out(cb)

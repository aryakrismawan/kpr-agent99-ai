from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import ALL_ROLES, MANAGERS, require_roles
from app.db.session import get_db
from app.models import Campaign, CampaignLead, User
from app.schemas.requests import AssignLeadsIn, CampaignCreate, CampaignPatch
from app.services import campaigns as svc
from app.services.app_settings import audit
from app.services.leads import paginate
from app.services.serializers import lead_out

router = APIRouter()


def _get(db: Session, cid: int) -> Campaign:
    c = db.get(Campaign, cid)
    if c is None:
        raise HTTPException(404, "Campaign not found")
    return c


def _run(db: Session, fn, *args):
    try:
        return fn(db, *args)
    except svc.CampaignError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return [svc.campaign_out(db, c) for c in db.scalars(select(Campaign).order_by(Campaign.created_at.desc())).all()]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignCreate, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    c = _run(db, svc.create_campaign, body.model_dump(exclude_none=True, mode="json"), user.id)
    audit(db, user.id, "create", "campaign", c.id)
    db.commit()
    return svc.campaign_out(db, c)


@router.get("/campaigns/{cid}")
def get_campaign(cid: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    return svc.campaign_out(db, _get(db, cid))


@router.patch("/campaigns/{cid}")
def patch_campaign(cid: int, body: CampaignPatch, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*MANAGERS))) -> dict:
    c = _get(db, cid)
    _run(db, svc.update_campaign, c, body.model_dump(exclude_none=True, mode="json"))
    audit(db, user.id, "update", "campaign", c.id)
    db.commit()
    return svc.campaign_out(db, c)


def _action(db: Session, cid: int, user: User, action: str, fn) -> dict:
    c = _get(db, cid)
    _run(db, fn, c)
    audit(db, user.id, action, "campaign", c.id)
    db.commit()
    return svc.campaign_out(db, c)


# Explicit routes (a catch-all "/{action}" would shadow POST /campaigns/{cid}/leads).
@router.post("/campaigns/{cid}/start")
def start(cid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    return _action(db, cid, user, "start", svc.start_campaign)


@router.post("/campaigns/{cid}/pause")
def pause(cid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    return _action(db, cid, user, "pause", svc.pause_campaign)


@router.post("/campaigns/{cid}/stop")
def stop(cid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))) -> dict:
    return _action(db, cid, user, "stop", svc.stop_campaign)


@router.post("/campaigns/{cid}/leads")
def assign_leads(cid: int, body: AssignLeadsIn, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*MANAGERS))) -> dict:
    if not body.all_eligible and not body.lead_ids:
        raise HTTPException(422, "Provide lead_ids or all_eligible=true")
    c = _get(db, cid)
    result = _run(db, svc.assign_leads, c, body.lead_ids, body.all_eligible)
    audit(db, user.id, "assign_leads", "campaign", c.id, {"assigned": result["assigned"]})
    db.commit()
    return result


@router.get("/campaigns/{cid}/leads")
def campaign_leads(cid: int, status: str | None = None, page: int = Query(1, ge=1),
                   page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    _get(db, cid)
    q = select(CampaignLead).where(CampaignLead.campaign_id == cid)
    if status:
        q = q.where(CampaignLead.status.in_(status.split(",")))
    q = q.order_by(CampaignLead.id)
    items, total = paginate(db, q, page, page_size)
    return {"items": [{"id": cl.id, "lead": lead_out(cl.lead, user), "status": cl.status.value, "attempts": cl.attempts,
                       "next_attempt_at": cl.next_attempt_at, "priority": cl.priority,
                       "last_outcome": cl.last_outcome.value if cl.last_outcome else None,
                       "excluded_reason": cl.excluded_reason} for cl in items],
            "total": total, "page": page, "page_size": page_size}

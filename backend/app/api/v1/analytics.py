from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import ALL_ROLES, require_roles
from app.db.session import get_db
from app.models import User
from app.services import analytics as svc

router = APIRouter(prefix="/analytics")


@router.get("/overview")
def overview(campaign_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    return svc.overview(db, campaign_id)


@router.get("/daily")
def daily(days: int = Query(14, ge=1, le=90), campaign_id: int | None = None, db: Session = Depends(get_db),
          _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return svc.daily(db, days, campaign_id)


@router.get("/interest-distribution")
def interest(campaign_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return svc.interest_distribution(db, campaign_id)


@router.get("/outcomes")
def outcomes(campaign_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return svc.outcome_distribution(db, campaign_id)


@router.get("/funnel")
def funnel(campaign_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return svc.funnel(db, campaign_id)


@router.get("/campaigns")
def campaigns(db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> list[dict]:
    return svc.campaigns_summary(db)

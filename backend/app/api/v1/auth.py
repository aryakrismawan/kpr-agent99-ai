from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import ADMIN, MANAGERS, get_current_user, require_roles
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import User
from app.schemas.requests import LoginIn, UserCreate, UserPatch
from app.services.app_settings import audit
from app.services.serializers import user_out

router = APIRouter()


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    audit(db, user.id, "login", "user", user.id)
    db.commit()
    return {"access_token": create_access_token(user.id, user.role.value), "token_type": "bearer", "user": user_out(user)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return user_out(user)


@router.get("/users")
def list_users(db: Session = Depends(get_db), _: User = Depends(require_roles(*MANAGERS))) -> list[dict]:
    return [user_out(u) for u in db.scalars(select(User).order_by(User.name)).all()]


@router.get("/users/agents")
def list_agents(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[dict]:
    """Minimal list for assignment dropdowns (id, name, role)."""
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.name)).all()
    return [{"id": u.id, "name": u.name, "role": u.role.value} for u in users]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), actor: User = Depends(require_roles(*ADMIN))) -> dict:
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    u = User(name=body.name, email=body.email.lower(), password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.flush()
    audit(db, actor.id, "create", "user", u.id, {"role": body.role.value})
    db.commit()
    return user_out(u)


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, db: Session = Depends(get_db),
               actor: User = Depends(require_roles(*ADMIN))) -> dict:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    if u.id == actor.id and (body.role not in (None, u.role) or body.is_active is False):
        raise HTTPException(409, "You cannot demote or deactivate yourself")
    if body.name is not None:
        u.name = body.name
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.password:
        u.password_hash = hash_password(body.password)
    audit(db, actor.id, "update", "user", u.id, body.model_dump(exclude={"password"}, exclude_none=True, mode="json"))
    db.commit()
    return user_out(u)

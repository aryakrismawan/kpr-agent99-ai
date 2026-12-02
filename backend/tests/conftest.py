"""Test fixtures. Every test runs against a fresh in-memory SQLite DB, with the synchronous task
backend and rules-based extraction: no network, no LLM, no real phone calls."""
from __future__ import annotations

import os

# Must be set before app.core.config is imported anywhere.
os.environ.update({
    "APP_ENV": "testing",
    "APP_MODE": "demo",
    "DATABASE_URL": "sqlite://",
    "TASK_BACKEND": "sync",
    "ENABLE_INPROCESS_SCHEDULER": "false",
    "VOICE_PROVIDER": "mock",
    "ALLOW_REAL_CALLS": "false",
    "EXTRACTION_MODE": "rules",
    "ANTHROPIC_API_KEY": "",
    "MOCK_EVENT_DELAY_SECONDS": "0",
    "MOCK_WEBHOOK_SECRET": "test-mock-secret",
    "JWT_SECRET": "test-secret-key-for-jwt-signing-32b",
    "RETELL_API_KEY": "",
    "VAPI_API_KEY": "",
    "BLAND_API_KEY": "",
    "LOG_LEVEL": "WARNING",
})

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, _build_engine, get_engine, reset_engine, set_engine  # noqa: E402
from app.domain.enums import UserRole  # noqa: E402
from app.models import User  # noqa: E402
from app.services.leads import create_lead  # noqa: E402

get_settings.cache_clear()

PASSWORDS = {
    UserRole.ADMIN: "admin-pass-123",
    UserRole.SUPERVISOR: "super-pass-123",
    UserRole.SALES_AGENT: "sales-pass-123",
    UserRole.VIEWER: "viewer-pass-123",
}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path) -> Iterator[None]:
    # File-backed (not shared in-memory) so separate sessions get real connection/transaction isolation,
    # like production. A rollback in the webhook dedupe path must not undo another session's work.
    reset_engine()
    set_engine(_build_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}"))
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield
    reset_engine()


@pytest.fixture
def db() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def users(db: Session) -> dict[UserRole, User]:
    out = {}
    for role, pw in PASSWORDS.items():
        u = User(name=f"{role.value.title()} User", email=f"{role.value.lower()}@test.local",
                 password_hash=hash_password(pw), role=role)
        db.add(u)
        out[role] = u
    db.commit()
    return out


@pytest.fixture
def admin(users) -> User:
    return users[UserRole.ADMIN]


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


def login(client: TestClient, role: UserRole) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": f"{role.value.lower()}@test.local", "password": PASSWORDS[role]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client, users):
    """auth(role) -> headers."""
    cache: dict[UserRole, dict[str, str]] = {}

    def _get(role: UserRole = UserRole.ADMIN) -> dict[str, str]:
        if role not in cache:
            cache[role] = login(client, role)
        return cache[role]

    return _get


def make_lead(db: Session, user: User | None, phone: str, *, name: str = "Test Lead", consent: bool = True,
              scenario: str | None = None, language: str = "auto"):
    lead = create_lead(db, {
        "full_name": name, "phone_number": phone, "language_preference": language,
        "consent_status": "GRANTED" if consent else "NONE",
        "consent_source": "Test: web form telemarketing checkbox" if consent else None,
        "mock_scenario": scenario,
    }, user, source="test")
    db.commit()
    return lead


@pytest.fixture
def lead_factory(db, admin):
    counter = {"n": 0}

    def _make(scenario: str | None = None, *, consent: bool = True, phone: str | None = None, **kw):
        counter["n"] += 1
        return make_lead(db, admin, phone or f"+62812300{counter['n']:05d}", scenario=scenario, consent=consent, **kw)

    return _make


@pytest.fixture
def campaign_factory(db, admin):
    from app.services.campaigns import assign_leads, create_campaign, start_campaign

    def _make(leads=None, *, start: bool = True, **data):
        payload = {"campaign_name": data.pop("campaign_name", "Test Campaign"), "provider": "mock", **data}
        c = create_campaign(db, payload, admin.id)
        if leads is not None:
            assign_leads(db, c, [ld.id for ld in leads], False)
        if start:
            start_campaign(db, c)
        db.commit()
        return c

    return _make

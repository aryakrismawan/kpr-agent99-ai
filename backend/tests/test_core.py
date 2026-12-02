"""Time-window math, masking, retention, and migration/model parity."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config

from app.core.logging import mask_phone
from app.core.timeutil import clamp_into_window, in_calling_window, local_day_bounds_utc, next_window_start
from app.core.timeutil import utcnow
from app.models import Call, WebhookEvent
from app.services.calls import create_call
from app.services.retention import apply_retention

JKT = ZoneInfo("Asia/Jakarta")
DAYS = [0, 1, 2, 3, 4, 5]  # Mon..Sat


def at(y, mo, d, h, mi=0) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=JKT)


def test_in_calling_window():
    assert in_calling_window(at(2026, 12, 2, 9, 0), "Asia/Jakarta", "09:00", "17:00", DAYS)
    assert in_calling_window(at(2026, 12, 2, 16, 59), "Asia/Jakarta", "09:00", "17:00", DAYS)
    assert not in_calling_window(at(2026, 12, 2, 17, 0), "Asia/Jakarta", "09:00", "17:00", DAYS)
    assert not in_calling_window(at(2026, 12, 2, 8, 59), "Asia/Jakarta", "09:00", "17:00", DAYS)
    assert not in_calling_window(at(2026, 12, 6, 10, 0), "Asia/Jakarta", "09:00", "17:00", DAYS)  # Sunday
    # evaluated in the campaign timezone regardless of the input tz
    utc_10am_wib = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)
    assert in_calling_window(utc_10am_wib, "Asia/Jakarta", "09:00", "17:00", DAYS)


def test_next_window_and_clamp():
    sat_evening = at(2026, 12, 5, 18, 0)
    nxt = next_window_start(sat_evening, "Asia/Jakarta", "09:00", "17:00", DAYS).astimezone(JKT)
    assert nxt == at(2026, 12, 7, 9, 0)  # skips Sunday -> Monday 09:00
    inside = at(2026, 12, 2, 11, 0)
    assert clamp_into_window(inside, "Asia/Jakarta", "09:00", "17:00", DAYS) == inside
    early = clamp_into_window(at(2026, 12, 2, 6, 30), "Asia/Jakarta", "09:00", "17:00", DAYS).astimezone(JKT)
    assert early == at(2026, 12, 2, 9, 0)


def test_local_day_bounds():
    start, end = local_day_bounds_utc("Asia/Jakarta", datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc))
    assert start == datetime(2026, 12, 2, 17, 0, tzinfo=timezone.utc)  # 00:00 WIB Dec 3
    assert end - start == timedelta(days=1)


def test_mask_phone():
    assert mask_phone("+6281234567890") == "+62812****890"
    assert "****" in mask_phone("+628123")
    assert mask_phone(None) in ("", None, "-")


def test_retention_purges_old_conversation_content(db, lead_factory):
    lead = lead_factory()
    call = create_call(db, lead, None, None, provider="mock")
    call.transcript = [{"role": "customer", "text": "rahasia"}]
    call.created_at = utcnow() - timedelta(days=400)
    db.add(WebhookEvent(provider="mock", event_id="old", event_type="call_ended",
                        received_at=utcnow() - timedelta(days=400)))
    db.commit()
    res = apply_retention(db)
    db.commit()
    db.expire_all()
    assert res["transcripts"] == 1 and res["webhook_events"] == 1
    assert db.get(Call, call.id).transcript is None


def test_migrations_match_models(tmp_path, monkeypatch):
    """`alembic upgrade head` then `alembic check`: the migration chain must equal the ORM metadata."""
    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    monkeypatch.chdir(backend)
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if autogenerate would produce changes
    command.downgrade(cfg, "base")


# ---------------------------------------------------------------- deployment safety
def _settings(**kw):
    from app.core.config import Settings

    return Settings(_env_file=None, **kw)


def test_production_refuses_default_secrets():
    import pytest

    from app.main import check_production_settings

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        check_production_settings(_settings(APP_ENV="production", JWT_SECRET="change-me", MOCK_WEBHOOK_SECRET="x" * 40))
    with pytest.raises(RuntimeError, match="MOCK_WEBHOOK_SECRET"):
        check_production_settings(_settings(APP_ENV="production", JWT_SECRET="j" * 40, MOCK_WEBHOOK_SECRET="mock-secret"))
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        check_production_settings(_settings(APP_ENV="production", JWT_SECRET="j" * 40, MOCK_WEBHOOK_SECRET="m" * 40,
                                            CORS_ORIGINS="*"))
    check_production_settings(_settings(APP_ENV="production", JWT_SECRET="j" * 40, MOCK_WEBHOOK_SECRET="m" * 40,
                                        CORS_ORIGINS="https://dash.example.com"))


def test_seed_live_mode_creates_only_admin(db, monkeypatch):
    from sqlalchemy import select

    from app import seed
    from app.models import User

    monkeypatch.setattr(seed, "get_settings", lambda: _settings(APP_MODE="live", SEED_ADMIN_EMAIL="ops@example.com"))
    seed.seed_users()
    emails = db.scalars(select(User.email)).all()
    assert emails == ["ops@example.com"]


def test_seed_refuses_weak_admin_password_in_production(monkeypatch):
    import pytest

    from app import seed

    monkeypatch.setattr(seed, "get_settings", lambda: _settings(APP_ENV="production", APP_MODE="live"))
    with pytest.raises(SystemExit, match="SEED_ADMIN_PASSWORD"):
        seed.seed_users()

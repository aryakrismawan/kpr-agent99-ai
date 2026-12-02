"""Demo data seeding.

    python -m app.seed            # seed if empty (users, leads, campaign, simulated calls)
    python -m app.seed --reset    # wipe all rows first
    python -m app.seed --users-only

Simulated calls run through the real pipeline (mock provider -> signed webhooks -> extraction ->
scoring -> dispositions). Only their timestamps are then spread over the past days so the
dashboard charts have history. This is DEMO data; it is never created in APP_MODE=live.
"""
from __future__ import annotations

import argparse
import logging
import random
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_engine, session_scope
from app.domain.enums import CampaignStatus, LanguageMode, UserRole
from app.models import Call, Callback, Campaign, Lead, LeadQualification, User
from app.services.campaigns import assign_leads, create_campaign, start_campaign
from app.services.compliance import add_to_dnc
from app.services.demo import run_simulation
from app.services.leads import create_lead

log = logging.getLogger("seed")

# (name, phone, language_pref, consent, scenario)
CURATED = [
    ("Budi Santoso", "+6281234567801", "auto", True, "highly_interested"),
    ("Siti Rahmawati", "+6281234567802", "auto", True, "interested"),
    ("Andi Wijaya", "+6281234567803", "auto", True, "maybe"),
    ("Dewi Lestari", "+6281234567804", "auto", True, "not_interested"),
    ("Agus Prasetyo", "+6281234567805", "auto", True, "no_active_mortgage"),
    ("Rina Kartika", "+6281234567806", "auto", True, "paid_off"),
    ("Hendra Gunawan", "+6281234567807", "auto", True, "no_answer"),
    ("Maya Sari", "+6281234567808", "auto", True, "busy"),
    ("Joko Susilo", "+6281234567809", "auto", True, "callback_requested"),
    ("Fitri Handayani", "+6281234567810", "auto", True, "do_not_contact"),
    ("Sarah Tan", "+6281234567811", "auto", True, "english_interested"),
    ("Kevin Halim", "+6281234567812", "auto", True, "language_switch"),
    ("Yuliana Putri", "+6281234567813", "auto", True, "wants_human"),
    ("Rudi Hartono", "+6281234567814", "auto", True, "asks_guaranteed_savings"),
    ("Nur Aini", "+6281234567815", "auto", True, "unknown_rate"),
    ("Bambang Sutrisno", "+6281234567816", "auto", True, "incomplete"),
    ("Lina Marlina", "+6281234567817", "auto", True, "voicemail"),
    ("Fajar Nugroho", "+6281234567818", "auto", True, "failed_recoverable"),
    ("Indah Permata", "+6281234567819", "auto", True, "highly_interested"),
    ("Michael Wong", "+6281234567820", "en", True, "english_interested"),
    ("Taufik Hidayat", "+6281234567821", "auto", True, "wrong_person"),
    ("Ratna Dewi", "+6281234567822", "auto", True, "interested"),
    ("Arif Setiawan", "+6281234567825", "auto", True, "maybe_no_consent"),
    ("Desi Anggraini", "+6281234567826", "auto", True, "maybe_no_consent"),
    ("Yusuf Maulana", "+6281234567827", "auto", True, "hung_up_midway"),
    # consent pending -> must never be called
    ("Eko Saputra", "+6281234567823", "auto", False, "highly_interested"),
    ("Wulan Sari", "+6281234567824", "auto", False, None),
]
FIRST = ["Adi", "Ayu", "Bayu", "Citra", "Dian", "Eka", "Fikri", "Gita", "Hadi", "Intan", "Kurnia", "Lukman", "Mega",
         "Nanda", "Oki", "Putri", "Rizky", "Sinta", "Tono", "Umar", "Vina", "Wahyu", "Yoga", "Zahra"]
LAST = ["Saputra", "Wibowo", "Kusuma", "Pratama", "Hidayat", "Setiawan", "Nugraha", "Siregar", "Lubis", "Sitompul",
        "Wahyudi", "Purnomo", "Halim", "Gunawan", "Susanto"]


WEAK_PASSWORDS = {"admin12345", "change-me", "password", "admin"}
DEMO_USERS = [
    ("Supervisor Demo", "supervisor@kpr.local", "supervisor123", UserRole.SUPERVISOR),
    ("Rani (Sales)", "rani@kpr.local", "sales12345", UserRole.SALES_AGENT),
    ("Dimas (Sales)", "dimas@kpr.local", "sales12345", UserRole.SALES_AGENT),
    ("Viewer Demo", "viewer@kpr.local", "viewer12345", UserRole.VIEWER),
]


def reset_db() -> None:
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def seed_users() -> None:
    """Create the first admin; demo role accounts (known passwords) only in APP_MODE=demo."""
    s = get_settings()
    if s.APP_ENV == "production" and (s.SEED_ADMIN_PASSWORD in WEAK_PASSWORDS or len(s.SEED_ADMIN_PASSWORD) < 12):
        raise SystemExit("Set a strong SEED_ADMIN_PASSWORD (12+ chars) before seeding in production")
    with session_scope() as db:
        if db.scalar(select(User.id).limit(1)):
            return
        users = [(s.SEED_ADMIN_NAME, s.SEED_ADMIN_EMAIL, s.SEED_ADMIN_PASSWORD, UserRole.ADMIN)]
        if s.APP_MODE == "demo" and s.APP_ENV != "production":
            users += DEMO_USERS
        for name, email, pw, role in users:
            db.add(User(name=name, email=email, password_hash=hash_password(pw), role=role))
    log.info("seeded users (admin: %s)", s.SEED_ADMIN_EMAIL)


def seed_demo(with_calls: bool = True) -> None:
    rng = random.Random(42)
    with session_scope() as db:
        if db.scalar(select(Lead.id).limit(1)):
            log.info("leads already present; skipping demo seed")
            return
        admin = db.scalar(select(User).where(User.role == UserRole.ADMIN))
        rows = list(CURATED)
        for i in range(36):
            phone = f"+62813{55500000 + i * 137:08d}"
            rows.append((f"{rng.choice(FIRST)} {rng.choice(LAST)}", phone, "auto", True, None))
        for name, phone, lang, consent, scenario in rows:
            data = {"full_name": name, "phone_number": phone, "language_preference": lang,
                    "consent_status": "GRANTED" if consent else "NONE",
                    "consent_source": "Demo: website lead form, telemarketing checkbox (2026-11)" if consent else None,
                    "mock_scenario": scenario}
            create_lead(db, data, admin, source="demo_seed")
        # A number that opted out earlier (suppression list)
        dnc_lead = create_lead(db, {"full_name": "Hari Kurniawan", "phone_number": "+6281234567899",
                                    "consent_status": "GRANTED", "consent_source": "Demo: branch form"}, admin,
                               source="demo_seed")
        add_to_dnc(db, dnc_lead, dnc_lead.phone_number, "Opted out via SMS STOP (demo)", source="demo_seed")
        camp = create_campaign(db, {
            "campaign_name": "KPR Takeover — Jabodetabek Pilot",
            "description": "Pilot campaign: homeowners with active KPR, consented web leads.",
            "provider": "mock", "language_mode": LanguageMode.AUTO.value, "daily_call_limit": 100,
            "max_concurrent_calls": 5,
        }, admin.id)
        create_campaign(db, {"campaign_name": "KPR Takeover — Surabaya (draft)", "provider": "mock",
                             "description": "Draft campaign awaiting consented lead list."}, admin.id)
        assign_leads(db, camp, None, all_eligible=True)
        start_campaign(db, camp)
        camp_id = camp.id
    if not with_calls:
        return
    result = run_simulation(camp_id, count=200, ignore_window=True)
    log.info("simulated %s calls: %s", result["initiated"], result["outcomes"])
    _spread_history(camp_id)
    _assign_agents()


def _spread_history(campaign_id: int) -> None:
    """Spread the simulated calls over the last 10 days (demo charts). Keeps ~35% on today."""
    rng = random.Random(7)
    with session_scope() as db:
        calls = db.scalars(select(Call).where(Call.campaign_id == campaign_id).order_by(Call.id)).unique().all()
        for c in calls:
            days = 0 if rng.random() < 0.35 else rng.randint(1, 9)
            if days == 0:
                continue
            delta = timedelta(days=days, minutes=rng.randint(-90, 90))
            for f in ("created_at", "started_at", "ended_at", "last_event_at"):
                v = getattr(c, f)
                if v is not None:
                    setattr(c, f, v - delta)
            if c.lead.last_call_at and c.lead.last_call_at >= c.created_at:
                c.lead.last_call_at = c.started_at or c.created_at
            for q in db.scalars(select(LeadQualification).where(LeadQualification.call_id == c.id)):
                q.created_at = q.created_at - delta


def _assign_agents() -> None:
    with session_scope() as db:
        agents = db.scalars(select(User).where(User.role == UserRole.SALES_AGENT).order_by(User.id)).all()
        if not agents:
            return
        hot = db.scalars(select(Lead).where(Lead.lead_category.in_(["HOT", "WARM"]), Lead.do_not_contact.is_(False))
                         .order_by(Lead.id)).all()
        for i, ld in enumerate(hot[: max(1, len(hot) // 2)]):
            agent = agents[i % len(agents)]
            ld.assigned_agent_id = agent.id
            ld.follow_up_status = "ASSIGNED"
            for cb in db.scalars(select(Callback).where(Callback.lead_id == ld.id, Callback.assigned_agent_id.is_(None))):
                if cb.callback_type.value == "HUMAN_CONSULTATION":
                    cb.assigned_agent_id = agent.id


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop & recreate all tables first (DESTROYS DATA)")
    parser.add_argument("--users-only", action="store_true")
    parser.add_argument("--no-calls", action="store_true")
    args = parser.parse_args()
    s = get_settings()
    configure_logging(s.LOG_LEVEL)
    if args.reset:
        if s.APP_ENV == "production":
            raise SystemExit("--reset is not allowed in production")
        reset_db()
    seed_users()
    if args.users_only or s.APP_MODE != "demo":
        return
    seed_demo(with_calls=not args.no_calls)
    with session_scope() as db:
        c = db.scalar(select(Campaign).where(Campaign.status == CampaignStatus.ACTIVE.value))
        log.info("demo ready. active campaign: %s", c.campaign_name if c else None)


if __name__ == "__main__":
    main()

"""Settings, scheduler control, demo simulation, agent sandbox."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.engine import run_script
from app.agent.prompt import build_agent_prompt
from app.core.config import get_settings
from app.core.deps import ADMIN, ALL_ROLES, MANAGERS, require_roles
from app.core.timeutil import utcnow
from app.db.session import get_db
from app.domain.enums import CampaignStatus, LanguageMode
from app.models import Campaign, User
from app.qualification.extractor import extract
from app.qualification.scoring import score_lead
from app.schemas.requests import GeneralSettingsIn, ScoringRulesIn, SimulateIn, TestCallIn
from app.services import app_settings
from app.services.demo import DemoError, run_simulation
from app.services.scheduler import in_window, run_tick, scheduler_mode
from app.voice.factory import list_provider_statuses
from app.voice.mock_scenarios import MOCK_SCENARIOS

router = APIRouter()


@router.get("/settings")
def get_settings_view(db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    s = get_settings()
    general = app_settings.get_general(db)
    return {
        "app_mode": s.APP_MODE, "app_env": s.APP_ENV, "voice_provider": s.VOICE_PROVIDER,
        "real_calls_allowed": s.ALLOW_REAL_CALLS, "recording_enabled": s.RECORDING_ENABLED,
        "providers": list_provider_statuses(s),
        "company_name": general["company_name"], "agent_name": general["agent_name"],
        "defaults": general["defaults"], "scoring_rules": app_settings.get_scoring_rules(db).model_dump(),
        "data_retention_days": general["data_retention_days"], "supported_languages": ["id", "en"],
        "extraction": {"mode": s.EXTRACTION_MODE, "llm_configured": bool(s.ANTHROPIC_API_KEY),
                       "llm_active": s.llm_extraction_enabled, "model": s.EXTRACTION_MODEL},
        "task_backend": s.TASK_BACKEND, "scheduler_mode": scheduler_mode(),
        "require_ai_call_consent": s.REQUIRE_AI_CALL_CONSENT,
        "estimated_cost_per_minute_usd": s.ESTIMATED_COST_PER_MINUTE_USD,
        "mock_scenarios": sorted(MOCK_SCENARIOS),
    }


@router.put("/settings/scoring")
def put_scoring(body: ScoringRulesIn, db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMIN))) -> dict:
    try:
        rules = app_settings.set_scoring_rules(db, body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    app_settings.audit(db, user.id, "update", "settings", None, {"scoring_rules": rules.model_dump()})
    db.commit()
    return rules.model_dump()


@router.put("/settings/general")
def put_general(body: GeneralSettingsIn, db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMIN))) -> dict:
    patch = body.model_dump(exclude_none=True)
    d = patch.get("defaults") or {}
    if d.get("calling_start_time") and d.get("calling_end_time") and d["calling_start_time"] >= d["calling_end_time"]:
        raise HTTPException(422, "calling_start_time must be before calling_end_time")
    result = app_settings.set_general(db, patch)
    app_settings.audit(db, user.id, "update", "settings", None, {"general": patch})
    db.commit()
    return result


@router.get("/scheduler/status")
def scheduler_status(db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))) -> dict:
    s = get_settings()
    state = app_settings.get_scheduler_state(db)
    active = db.scalars(select(Campaign).where(Campaign.status == CampaignStatus.ACTIVE.value)).all()
    now = utcnow()
    return {"mode": scheduler_mode(), "enabled": scheduler_mode() != "manual", "tick_seconds": s.SCHEDULER_TICK_SECONDS,
            "last_tick_at": state.get("last_tick_at"), "last_result": state.get("last_result"),
            "active_campaigns": len(active), "in_window_campaigns": sum(1 for c in active if in_window(c, now))}


@router.post("/scheduler/tick")
async def scheduler_tick(user: User = Depends(require_roles(*MANAGERS))) -> dict:
    return await run_in_threadpool(run_tick)


@router.post("/demo/simulate")
async def demo_simulate(body: SimulateIn, user: User = Depends(require_roles(*MANAGERS))) -> dict:
    if get_settings().APP_ENV == "production" and get_settings().APP_MODE != "demo":
        raise HTTPException(403, "Simulation disabled in live production mode")
    try:
        return await run_in_threadpool(run_simulation, body.campaign_id, body.count, body.ignore_window)
    except DemoError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/agent/prompt")
def agent_prompt(language_mode: LanguageMode = LanguageMode.AUTO, db: Session = Depends(get_db),
                 _: User = Depends(require_roles(*MANAGERS))) -> dict:
    g = app_settings.get_general(db)
    return {"language_mode": language_mode.value, "prompt": build_agent_prompt(g["company_name"], g["agent_name"], language_mode)}


@router.post("/agent/test-conversation")
def agent_test(body: TestCallIn, db: Session = Depends(get_db), _: User = Depends(require_roles(*MANAGERS))) -> dict:
    """Run scripted customer turns through the conversation engine + extractor. No phone call is made."""
    g = app_settings.get_general(db)
    s = get_settings()
    now = utcnow()
    eng = run_script(body.customer_turns, customer_name=body.customer_name, company_name=g["company_name"],
                     agent_name=g["agent_name"], language_mode=body.language_mode, now=now, tz_name=s.CALLING_TIMEZONE)
    x = extract(eng.transcript, settings=s, reference_time=now, customer_name=body.customer_name, tz_name=s.CALLING_TIMEZONE)
    sc = score_lead(x, app_settings.get_scoring_rules(db))
    return {"transcript": [t.model_dump() for t in eng.transcript], "ended": eng.ended, "end_reason": eng.state.end_reason,
            "final_language": eng.state.language, "extraction": x.model_dump(mode="json"), "score": sc.model_dump(mode="json")}


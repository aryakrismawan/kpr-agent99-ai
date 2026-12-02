"""FastAPI application factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import analytics, auth, callbacks, calls, campaigns, leads, system, webhooks
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine

log = logging.getLogger(__name__)


def check_production_settings(s) -> None:
    """Refuse to boot production with default/weak secrets."""
    problems = []
    if s.JWT_SECRET in ("change-me", "") or len(s.JWT_SECRET) < 32:
        problems.append("JWT_SECRET must be a random string of 32+ characters")
    if s.MOCK_WEBHOOK_SECRET in ("mock-secret", ""):
        problems.append("MOCK_WEBHOOK_SECRET must not be the default")
    if any(o.strip() == "*" for o in s.cors_origin_list):
        problems.append("CORS_ORIGINS must list explicit origins in production")
    if problems:
        raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.LOG_LEVEL)
    if s.APP_ENV == "production":
        check_production_settings(s)
    if s.VOICE_PROVIDER != "mock" and not s.ALLOW_REAL_CALLS:
        log.warning("VOICE_PROVIDER=%s but ALLOW_REAL_CALLS=false: real dialing is blocked", s.VOICE_PROVIDER)
    if s.APP_ENV != "testing":
        from app.services.scheduler import start_inprocess_scheduler

        start_inprocess_scheduler()
    yield
    from app.services.scheduler import stop_inprocess_scheduler
    from app.workers.dispatch import shutdown

    stop_inprocess_scheduler()
    shutdown()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="KPR Agent99 AI", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs" if s.APP_ENV != "production" else None, redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    for r in (auth, leads, campaigns, calls, callbacks, webhooks, analytics, system):
        app.include_router(r.router, prefix=s.API_PREFIX)

    @app.get("/health")
    @app.get(f"{s.API_PREFIX}/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready")
    @app.get(f"{s.API_PREFIX}/health/ready")
    def ready() -> dict:
        db_ok = True
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            db_ok = False
        redis_state = None
        if s.TASK_BACKEND == "celery":
            try:
                import redis

                redis.Redis.from_url(s.REDIS_URL, socket_connect_timeout=1).ping()
                redis_state = "ok"
            except Exception:  # noqa: BLE001
                redis_state = "unavailable"
        status = "ok" if db_ok and redis_state in (None, "ok") else "degraded"
        return {"status": status, "database": "ok" if db_ok else "unavailable", "redis": redis_state,
                "provider": s.VOICE_PROVIDER, "real_calls_allowed": s.ALLOW_REAL_CALLS}

    return app


app = create_app()

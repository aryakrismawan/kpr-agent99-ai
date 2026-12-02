"""Application settings (env-driven). See docs/API_CONTRACT.md §2 and .env.example."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    APP_ENV: Literal["development", "testing", "production"] = "development"
    APP_MODE: Literal["demo", "live"] = "demo"
    LOG_LEVEL: str = "INFO"
    API_PREFIX: str = "/api/v1"

    # --- Infra ---
    DATABASE_URL: str = "sqlite:///./kpr.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    TASK_BACKEND: Literal["inprocess", "celery", "sync"] = "inprocess"
    ENABLE_INPROCESS_SCHEDULER: bool = True
    SCHEDULER_TICK_SECONDS: int = 60
    INPROCESS_WORKERS: int = 8

    # --- Auth ---
    JWT_SECRET: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 480
    CORS_ORIGINS: str = "http://localhost:3000"
    SEED_ADMIN_EMAIL: str = "admin@kpr.local"
    SEED_ADMIN_PASSWORD: str = "admin12345"
    SEED_ADMIN_NAME: str = "Campaign Admin"

    # --- Voice ---
    VOICE_PROVIDER: Literal["mock", "retell", "vapi", "bland"] = "mock"
    ALLOW_REAL_CALLS: bool = False
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    PROVIDER_HTTP_TIMEOUT_SECONDS: float = 20.0

    RETELL_API_KEY: str = ""
    RETELL_AGENT_ID: str = ""
    RETELL_FROM_NUMBER: str = ""
    RETELL_WEBHOOK_SECRET: str = ""  # defaults to RETELL_API_KEY (Retell signs with the API key)
    RETELL_BASE_URL: str = "https://api.retellai.com"

    VAPI_API_KEY: str = ""
    VAPI_ASSISTANT_ID: str = ""
    VAPI_PHONE_NUMBER_ID: str = ""
    VAPI_WEBHOOK_SECRET: str = ""
    VAPI_BASE_URL: str = "https://api.vapi.ai"

    BLAND_API_KEY: str = ""
    BLAND_FROM_NUMBER: str = ""
    BLAND_WEBHOOK_SECRET: str = ""
    BLAND_BASE_URL: str = "https://api.bland.ai"

    MOCK_WEBHOOK_SECRET: str = "mock-secret"
    MOCK_EVENT_DELAY_SECONDS: float = 1.5

    # --- Extraction ---
    ANTHROPIC_API_KEY: str = ""
    EXTRACTION_MODE: Literal["rules", "llm", "auto"] = "auto"
    EXTRACTION_MODEL: str = "claude-opus-5-5"

    # --- Business ---
    COMPANY_NAME: str = "Agent99 Mortgage Advisory"
    AGENT_NAME: str = "Sari"
    DAILY_CALL_LIMIT: int = Field(default=100, ge=1, le=10000)
    MAX_RETRIES: int = Field(default=2, ge=0, le=10)
    RETRY_INTERVAL_MINUTES: int = Field(default=120, ge=1)
    MAX_CONCURRENT_CALLS: int = Field(default=5, ge=1, le=100)
    CALLING_TIMEZONE: str = "Asia/Jakarta"
    CALLING_START_TIME: str = "09:00"
    CALLING_END_TIME: str = "17:00"
    CALLING_DAYS: str = "0,1,2,3,4,5"  # Mon..Sat (Mon=0)
    DATA_RETENTION_DAYS: int = 365
    RECORDING_ENABLED: bool = False
    ESTIMATED_COST_PER_MINUTE_USD: float = 0.12
    REQUIRE_AI_CALL_CONSENT: bool = False

    @field_validator("CALLING_START_TIME", "CALLING_END_TIME")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        h, m = v.split(":")
        if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
            raise ValueError("time must be HH:MM")
        return f"{int(h):02d}:{int(m):02d}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def calling_days_list(self) -> list[int]:
        return [int(d) for d in self.CALLING_DAYS.split(",") if d.strip() != ""]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def llm_extraction_enabled(self) -> bool:
        return self.EXTRACTION_MODE in ("llm", "auto") and bool(self.ANTHROPIC_API_KEY)


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Pydantic request bodies (responses are plain dicts built by app.services.serializers)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.domain.enums import (
    CallbackStatus,
    CallbackType,
    ConsentStatus,
    ConsentType,
    CustomerInterest,
    FollowUpStatus,
    InterestType,
    LanguageMode,
    LeadCategory,
    MortgageStatus,
    UserRole,
)
from app.qualification.scoring import ScoringRules


class LoginIn(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.SALES_AGENT


class UserPatch(BaseModel):
    name: str | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class LeadCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    phone_number: str = Field(min_length=6, max_length=24)
    language_preference: Literal["auto", "id", "en"] = "auto"
    consent_status: Literal["GRANTED", "NONE"] = "NONE"
    consent_source: str | None = Field(default=None, max_length=255)
    mortgage_bank: str | None = Field(default=None, max_length=120)
    monthly_installment: int | None = Field(default=None, ge=0, le=10_000_000_000)
    outstanding_balance: int | None = Field(default=None, ge=0, le=100_000_000_000)
    mock_scenario: str | None = None


class LeadPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=160)
    language_preference: Literal["auto", "id", "en"] | None = None
    mortgage_status: MortgageStatus | None = None
    mortgage_bank: str | None = Field(default=None, max_length=120)
    mortgage_duration: float | None = Field(default=None, ge=0, le=40)
    remaining_tenure: float | None = Field(default=None, ge=0, le=40)
    outstanding_balance: int | None = Field(default=None, ge=0, le=100_000_000_000)
    monthly_installment: int | None = Field(default=None, ge=0, le=10_000_000_000)
    interest_rate: float | None = Field(default=None, gt=0, le=30)
    interest_type: InterestType | None = None
    customer_interest: CustomerInterest | None = None
    follow_up_consent: bool | None = None
    preferred_callback_time: datetime | None = None
    follow_up_status: FollowUpStatus | None = None
    assigned_agent_id: int | None = None
    lead_category: LeadCategory | None = None


class ConsentIn(BaseModel):
    consent_type: ConsentType = ConsentType.TELEMARKETING_CALL
    consent_status: ConsentStatus
    consent_source: str = Field(min_length=3, max_length=255)


class DncIn(BaseModel):
    reason: str = Field(default="Requested by customer", max_length=255)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class CampaignCreate(BaseModel):
    campaign_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    daily_call_limit: int | None = Field(default=None, ge=1, le=10000)
    calling_start_time: str | None = None
    calling_end_time: str | None = None
    calling_days: list[int] | None = None
    timezone: str | None = None
    language_mode: LanguageMode | None = None
    provider: Literal["mock", "retell", "vapi", "bland"] | None = None
    max_retries: int | None = Field(default=None, ge=0, le=10)
    retry_interval_minutes: int | None = Field(default=None, ge=1, le=10080)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=100)


class CampaignPatch(CampaignCreate):
    campaign_name: str | None = Field(default=None, min_length=1, max_length=160)  # type: ignore[assignment]


class AssignLeadsIn(BaseModel):
    lead_ids: list[int] | None = None
    all_eligible: bool = False


class CallCreate(BaseModel):
    lead_id: int
    campaign_id: int | None = None
    ignore_window: bool = False


class CallbackCreate(BaseModel):
    lead_id: int
    scheduled_at: datetime
    callback_type: CallbackType = CallbackType.HUMAN_CONSULTATION
    assigned_agent_id: int | None = None
    notes: str | None = Field(default=None, max_length=4000)


class CallbackPatch(BaseModel):
    scheduled_at: datetime | None = None
    callback_status: CallbackStatus | None = None
    assigned_agent_id: int | None = None
    notes: str | None = Field(default=None, max_length=4000)


class GeneralDefaults(BaseModel):
    daily_call_limit: int | None = Field(default=None, ge=1, le=10000)
    max_retries: int | None = Field(default=None, ge=0, le=10)
    retry_interval_minutes: int | None = Field(default=None, ge=1, le=10080)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=100)
    calling_timezone: str | None = None
    calling_start_time: str | None = None
    calling_end_time: str | None = None
    calling_days: list[int] | None = None


class GeneralSettingsIn(BaseModel):
    defaults: GeneralDefaults | None = None
    data_retention_days: int | None = Field(default=None, ge=7, le=3650)
    company_name: str | None = Field(default=None, max_length=120)
    agent_name: str | None = Field(default=None, max_length=60)


class ScoringRulesIn(ScoringRules):
    pass


class SimulateIn(BaseModel):
    campaign_id: int
    count: int = Field(default=10, ge=1, le=200)
    ignore_window: bool = True


class TestCallIn(BaseModel):
    """Sandbox: run a scripted conversation against the engine + extractor (no phone call)."""
    customer_turns: list[str] = Field(min_length=1, max_length=40)
    customer_name: str = "Bapak/Ibu"
    language_mode: LanguageMode = LanguageMode.AUTO

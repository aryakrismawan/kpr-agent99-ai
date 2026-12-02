"""Structured extraction result (validated). Unknown values are None — never invented."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.enums import CallOutcome, CustomerInterest, InterestType, MortgageStatus


class ExtractionResult(BaseModel):
    customer_name: str | None = None
    language: Literal["id", "en"] | None = None
    mortgage_status: MortgageStatus = MortgageStatus.UNKNOWN
    mortgage_bank: str | None = None
    mortgage_duration_years: float | None = None
    remaining_tenure_years: float | None = None
    monthly_installment: int | None = None  # IDR
    outstanding_balance: int | None = None  # IDR
    interest_rate: float | None = None  # percent
    interest_type: InterestType = InterestType.UNKNOWN
    customer_interest: CustomerInterest = CustomerInterest.UNKNOWN
    interested_in_lower_installments: bool | None = None
    interested_in_lower_interest: bool | None = None
    follow_up_consent: bool | None = None
    preferred_callback_time: datetime | None = None
    callback_requested: bool = False
    wants_human: bool = False
    do_not_contact: bool = False
    wrong_person: bool = False
    declined_conversation: bool = False
    call_outcome: CallOutcome = CallOutcome.PENDING
    summary: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    field_confidence: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, str] = Field(default_factory=dict)
    extraction_method: Literal["rules", "llm"] = "rules"
    extraction_errors: list[str] = Field(default_factory=list)

    # --- validation: drop implausible values instead of storing garbage -------------
    @field_validator("monthly_installment", "outstanding_balance")
    @classmethod
    def _money(cls, v: int | None) -> int | None:
        if v is None:
            return None
        if v < 0 or v > 10_000_000_000:
            return None
        return int(v)

    @field_validator("interest_rate")
    @classmethod
    def _rate(cls, v: float | None) -> float | None:
        if v is None:
            return None
        return v if 0 < v <= 30 else None

    @field_validator("mortgage_duration_years", "remaining_tenure_years")
    @classmethod
    def _duration(cls, v: float | None) -> float | None:
        if v is None:
            return None
        return round(float(v), 2) if 0 <= v <= 40 else None

    def known_fields(self) -> dict[str, object]:
        keys = ["mortgage_bank", "mortgage_duration_years", "remaining_tenure_years", "monthly_installment",
                "outstanding_balance", "interest_rate"]
        return {k: getattr(self, k) for k in keys if getattr(self, k) is not None}

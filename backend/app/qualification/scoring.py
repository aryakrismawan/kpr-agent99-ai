"""Configurable lead scoring (business prioritisation — NOT a credit/eligibility decision)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.domain.enums import CustomerInterest, LeadCategory, MortgageStatus
from app.qualification.schemas import ExtractionResult


class ScoringRules(BaseModel):
    active_mortgage: int = Field(default=30, ge=0, le=100)
    mortgage_over_2_years: int = Field(default=10, ge=0, le=100)
    has_remaining_tenure: int = Field(default=10, ge=0, le=100)
    lower_installments: int = Field(default=15, ge=0, le=100)
    lower_interest: int = Field(default=15, ge=0, le=100)
    refinancing_interest: int = Field(default=20, ge=0, le=100)
    consultation_agreed: int = Field(default=30, ge=0, le=100)
    hot_min: int = Field(default=70, ge=1, le=100)
    warm_min: int = Field(default=40, ge=0, le=100)
    cap_not_interested_to_cold: bool = True


class ScoreResult(BaseModel):
    score: int
    category: LeadCategory
    breakdown: dict[str, int]


def categorize(score: int, rules: ScoringRules) -> LeadCategory:
    if score >= rules.hot_min:
        return LeadCategory.HOT
    if score >= rules.warm_min:
        return LeadCategory.WARM
    return LeadCategory.COLD


def score_lead(x: ExtractionResult, rules: ScoringRules | None = None) -> ScoreResult:
    rules = rules or ScoringRules()
    b: dict[str, int] = {}
    if x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE:
        b["active_mortgage"] = rules.active_mortgage
        if x.mortgage_duration_years is not None and x.mortgage_duration_years > 2:
            b["mortgage_over_2_years"] = rules.mortgage_over_2_years
        if x.remaining_tenure_years is not None and x.remaining_tenure_years > 0:
            b["has_remaining_tenure"] = rules.has_remaining_tenure
    if x.interested_in_lower_installments:
        b["lower_installments"] = rules.lower_installments
    if x.interested_in_lower_interest:
        b["lower_interest"] = rules.lower_interest
    if x.customer_interest in (CustomerInterest.HIGHLY_INTERESTED, CustomerInterest.INTERESTED):
        b["refinancing_interest"] = rules.refinancing_interest
    if x.follow_up_consent:
        b["consultation_agreed"] = rules.consultation_agreed
    score = min(100, sum(b.values()))
    category = categorize(score, rules)
    if rules.cap_not_interested_to_cold and x.customer_interest == CustomerInterest.NOT_INTERESTED:
        category = LeadCategory.COLD
    if x.do_not_contact:
        category = LeadCategory.COLD
    return ScoreResult(score=score, category=category, breakdown=b)

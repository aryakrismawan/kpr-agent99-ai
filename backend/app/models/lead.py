from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.db.base import Base, StrEnumType, UTCDateTime
from app.domain.enums import (
    CallOutcome,
    ContactEligibility,
    CustomerInterest,
    FollowUpStatus,
    InterestType,
    LeadCategory,
    MortgageStatus,
)


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_category_score", "lead_category", "lead_score"),
        Index("ix_leads_eligibility", "contact_eligibility_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(160))
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # E.164
    language_preference: Mapped[str] = mapped_column(String(8), default="auto")  # auto|id|en

    mortgage_status: Mapped[MortgageStatus] = mapped_column(
        StrEnumType(MortgageStatus), default=MortgageStatus.UNKNOWN
    )
    mortgage_bank: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mortgage_duration: Mapped[float | None] = mapped_column(Float, nullable=True)  # years elapsed
    remaining_tenure: Mapped[float | None] = mapped_column(Float, nullable=True)  # years left
    outstanding_balance: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # IDR
    monthly_installment: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # IDR
    interest_rate: Mapped[float | None] = mapped_column(Float, nullable=True)  # percent
    interest_type: Mapped[InterestType] = mapped_column(StrEnumType(InterestType), default=InterestType.UNKNOWN)
    customer_interest: Mapped[CustomerInterest] = mapped_column(
        StrEnumType(CustomerInterest), default=CustomerInterest.UNKNOWN
    )
    lead_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lead_category: Mapped[LeadCategory] = mapped_column(StrEnumType(LeadCategory), default=LeadCategory.UNSCORED)
    follow_up_consent: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    preferred_callback_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    do_not_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    contact_eligibility_status: Mapped[ContactEligibility] = mapped_column(
        StrEnumType(ContactEligibility), default=ContactEligibility.PENDING_CONSENT
    )
    follow_up_status: Mapped[FollowUpStatus] = mapped_column(StrEnumType(FollowUpStatus), default=FollowUpStatus.NEW)
    assigned_agent_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    last_call_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_call_outcome: Mapped[CallOutcome | None] = mapped_column(StrEnumType(CallOutcome), nullable=True)
    source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # e.g. {"mock_scenario": ...}
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    assigned_agent = relationship("User", lazy="joined")


class LeadNote(Base):
    __tablename__ = "lead_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    author = relationship("User", lazy="joined")

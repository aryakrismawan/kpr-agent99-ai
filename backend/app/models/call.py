from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.db.base import Base, StrEnumType, UTCDateTime
from app.domain.enums import CallOutcome, CallStatus


class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (
        Index("ix_calls_campaign_created", "campaign_id", "created_at"),
        Index("ix_calls_status", "call_status"),
        Index("ix_calls_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    campaign_lead_id: Mapped[int | None] = mapped_column(
        ForeignKey("campaign_leads.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(20))
    provider_call_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    call_status: Mapped[CallStatus] = mapped_column(StrEnumType(CallStatus), default=CallStatus.QUEUED)
    call_outcome: Mapped[CallOutcome] = mapped_column(StrEnumType(CallOutcome), default=CallOutcome.PENDING)
    language_detected: Mapped[str | None] = mapped_column(String(8), nullable=True)
    call_duration: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    transcript: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recording_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recoverable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    provider_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_callback: Mapped[bool] = mapped_column(Boolean, default=False)
    disposition_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    lead = relationship("Lead", lazy="joined")
    campaign = relationship("Campaign", lazy="joined")

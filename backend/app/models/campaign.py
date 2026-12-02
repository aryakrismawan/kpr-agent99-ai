from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.db.base import Base, StrEnumType, UTCDateTime
from app.domain.enums import CallOutcome, CampaignLeadStatus, CampaignStatus, LanguageMode


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    daily_call_limit: Mapped[int] = mapped_column(Integer, default=100)
    calling_start_time: Mapped[str] = mapped_column(String(5), default="09:00")
    calling_end_time: Mapped[str] = mapped_column(String(5), default="17:00")
    calling_days: Mapped[list[Any]] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4, 5])
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Jakarta")
    language_mode: Mapped[LanguageMode] = mapped_column(StrEnumType(LanguageMode), default=LanguageMode.AUTO)
    provider: Mapped[str] = mapped_column(String(20), default="mock")
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    retry_interval_minutes: Mapped[int] = mapped_column(Integer, default=120)
    max_concurrent_calls: Mapped[int] = mapped_column(Integer, default=5)
    status: Mapped[CampaignStatus] = mapped_column(StrEnumType(CampaignStatus), default=CampaignStatus.DRAFT)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class CampaignLead(Base):
    __tablename__ = "campaign_leads"
    __table_args__ = (
        UniqueConstraint("campaign_id", "lead_id", name="uq_campaign_leads_campaign_lead"),
        Index("ix_campaign_leads_queue", "campaign_id", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    status: Mapped[CampaignLeadStatus] = mapped_column(
        StrEnumType(CampaignLeadStatus), default=CampaignLeadStatus.PENDING
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    last_call_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_outcome: Mapped[CallOutcome | None] = mapped_column(StrEnumType(CallOutcome), nullable=True)
    excluded_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    lead = relationship("Lead", lazy="joined")
    campaign = relationship("Campaign", lazy="joined")

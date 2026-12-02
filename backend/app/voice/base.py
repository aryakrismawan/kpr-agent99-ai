"""Provider-agnostic voice interface. Business logic only ever talks to these types."""
from __future__ import annotations

import hmac
from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.enums import CallStatus, EventType, LanguageMode


class TranscriptTurn(BaseModel):
    role: Literal["agent", "customer"]
    text: str
    timestamp_ms: int | None = None


class OutboundCallRequest(BaseModel):
    call_id: int
    lead_id: int
    campaign_id: int | None = None
    phone_number: str
    customer_name: str
    language_mode: LanguageMode = LanguageMode.AUTO
    company_name: str
    agent_name: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class OutboundCallResult(BaseModel):
    provider_call_id: str
    status: CallStatus
    raw: dict[str, Any] = Field(default_factory=dict)


class CallDetails(BaseModel):
    provider_call_id: str
    status: CallStatus
    duration_seconds: int | None = None
    transcript: list[TranscriptTurn] | None = None
    recording_url: str | None = None
    language_detected: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    end_reason: str | None = None
    cost_usd: float | None = None


class NormalizedEvent(BaseModel):
    provider: str
    event_id: str
    event_type: EventType
    provider_call_id: str
    occurred_at: datetime
    status: CallStatus | None = None
    duration_seconds: int | None = None
    transcript: list[TranscriptTurn] | None = None
    recording_url: str | None = None
    language_detected: str | None = None
    end_reason: str | None = None  # no_answer|busy|customer_hangup|agent_hangup|voicemail|error
    failure_reason: str | None = None
    recoverable: bool | None = None
    cost_usd: float | None = None
    summary: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class VoiceProviderError(Exception):
    """Provider call failed. `recoverable` hints whether a retry makes sense."""

    def __init__(self, message: str, *, recoverable: bool = True) -> None:
        super().__init__(message)
        self.recoverable = recoverable


class RealCallsDisabledError(VoiceProviderError):
    def __init__(self, provider: str) -> None:
        super().__init__(
            f"Real calls are disabled (ALLOW_REAL_CALLS=false); refusing to dial via '{provider}'.",
            recoverable=False,
        )


class ProviderNotConfiguredError(VoiceProviderError):
    def __init__(self, provider: str, missing: list[str]) -> None:
        super().__init__(f"Provider '{provider}' is not configured; missing: {', '.join(missing)}", recoverable=False)


class InvalidWebhookError(VoiceProviderError):
    def __init__(self, message: str = "invalid webhook signature") -> None:
        super().__init__(message, recoverable=False)


ImplementationStatus = Literal["full", "adapter-only", "mock"]


class VoiceProvider(ABC):
    name: str = "base"
    is_real: bool = True
    implementation_status: ImplementationStatus = "adapter-only"

    @abstractmethod
    def create_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult: ...

    @abstractmethod
    def get_call_details(self, provider_call_id: str) -> CallDetails: ...

    def get_call_status(self, provider_call_id: str) -> CallStatus:
        return self.get_call_details(provider_call_id).status

    @abstractmethod
    def end_call(self, provider_call_id: str) -> None: ...

    @abstractmethod
    def validate_webhook_signature(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> bool: ...

    @abstractmethod
    def parse_webhook(self, body: bytes) -> list[NormalizedEvent]: ...

    def handle_webhook(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> list[NormalizedEvent]:
        """Validate signature (raises InvalidWebhookError) then parse into normalized events."""
        if not self.validate_webhook_signature(body, _lower(headers), query or {}):
            raise InvalidWebhookError()
        return self.parse_webhook(body)

    def get_transcript(self, provider_call_id: str) -> list[TranscriptTurn]:
        return self.get_call_details(provider_call_id).transcript or []

    def get_recording(self, provider_call_id: str) -> str | None:
        return self.get_call_details(provider_call_id).recording_url

    @abstractmethod
    def is_configured(self) -> bool: ...

    def missing_config(self) -> list[str]:
        return []


def _lower(headers: Mapping[str, str]) -> dict[str, str]:
    return {k.lower(): v for k, v in headers.items()}


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))

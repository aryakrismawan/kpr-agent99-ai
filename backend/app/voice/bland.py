"""Bland AI adapter (adapter-only: implemented from docs, not exercised against the live API).

Docs (verified 2026-12-02): POST /v1/calls (phone_number, task, language, from, webhook, metadata,
record), GET /v1/calls/{id}. Bland's post-call webhook *signing* scheme could not be verified, so this
adapter authenticates webhooks with a per-deployment secret token embedded in the webhook URL
(`?token=<BLAND_WEBHOOK_SECRET>`) — our own scheme, independent of Bland.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from app.agent.prompt import build_agent_prompt
from app.domain.enums import CallStatus, EventType, LanguageMode
from app.voice.base import (
    CallDetails,
    NormalizedEvent,
    OutboundCallRequest,
    OutboundCallResult,
    TranscriptTurn,
    VoiceProviderError,
    constant_time_equals,
)
from app.voice.http_base import HttpVoiceProvider


def map_status(d: dict) -> tuple[CallStatus, str | None, bool | None]:
    st = d.get("status")
    if d.get("answered_by") == "voicemail":
        return CallStatus.COMPLETED, "voicemail", None
    if st == "completed":
        return CallStatus.COMPLETED, "agent_hangup" if d.get("call_ended_by") == "ASSISTANT" else "customer_hangup", None
    if st == "no-answer":
        return CallStatus.NO_ANSWER, "no_answer", True
    if st == "busy":
        return CallStatus.BUSY, "busy", True
    if st == "canceled":
        return CallStatus.CANCELED, None, False
    if st == "failed":
        return CallStatus.FAILED, "error", True
    return CallStatus.IN_PROGRESS, None, None


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _transcript(items: Any) -> list[TranscriptTurn] | None:
    if not isinstance(items, list):
        return None
    out = [TranscriptTurn(role="customer" if i.get("user") == "user" else "agent", text=i.get("text", "").strip())
           for i in items if i.get("user") in ("user", "assistant") and (i.get("text") or "").strip()]
    return out or None


class BlandProvider(HttpVoiceProvider):
    name = "bland"
    is_real = True
    implementation_status = "adapter-only"

    def __init__(self, settings: Any, client=None) -> None:
        super().__init__(settings, client)
        self.base_url = settings.BLAND_BASE_URL

    def _headers(self) -> dict[str, str]:
        return {"authorization": self.settings.BLAND_API_KEY, "Content-Type": "application/json"}

    def missing_config(self) -> list[str]:
        return [k for k in ("BLAND_API_KEY", "BLAND_FROM_NUMBER", "BLAND_WEBHOOK_SECRET") if not getattr(self.settings, k, "")]

    def create_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        self._guard_outbound()
        s = self.settings
        webhook = f"{s.PUBLIC_BASE_URL.rstrip('/')}{s.API_PREFIX}/webhooks/bland?token={quote(s.BLAND_WEBHOOK_SECRET)}"
        payload = {
            "phone_number": req.phone_number,
            "from": s.BLAND_FROM_NUMBER,
            "task": build_agent_prompt(req.company_name, req.agent_name, req.language_mode).replace(
                "{{customer_name}}", req.customer_name),
            "language": "en" if req.language_mode == LanguageMode.EN else "id",
            "webhook": webhook,
            "record": bool(s.RECORDING_ENABLED),
            "metadata": {"call_id": req.call_id, "lead_id": req.lead_id, "campaign_id": req.campaign_id},
            "timezone": s.CALLING_TIMEZONE,
        }
        data = self._request("POST", "/v1/calls", json=payload)
        if data.get("status") != "success" or not data.get("call_id"):
            raise VoiceProviderError(f"bland: {data.get('message') or 'call not created'}", recoverable=True)
        return OutboundCallResult(provider_call_id=str(data["call_id"]), status=CallStatus.INITIATED,
                                  raw={"call_id": data["call_id"]})

    def get_call_details(self, provider_call_id: str) -> CallDetails:
        d = self._request("GET", f"/v1/calls/{provider_call_id}")
        status, end_reason, _ = map_status(d)
        length = d.get("call_length")
        return CallDetails(provider_call_id=provider_call_id, status=status,
                           duration_seconds=int(float(length) * 60) if length else None,
                           transcript=_transcript(d.get("transcripts")), recording_url=d.get("recording_url"),
                           started_at=_dt(d.get("started_at")), ended_at=_dt(d.get("end_at")),
                           end_reason=end_reason, cost_usd=d.get("price"))

    def end_call(self, provider_call_id: str) -> None:
        raise VoiceProviderError("bland: end-call endpoint not verified; not implemented", recoverable=False)

    def validate_webhook_signature(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> bool:
        secret = self.settings.BLAND_WEBHOOK_SECRET
        token = (query or {}).get("token", "")
        return bool(secret) and bool(token) and constant_time_equals(token, secret)

    def parse_webhook(self, body: bytes) -> list[NormalizedEvent]:
        d = json.loads(body) or {}
        call_id = d.get("call_id")
        if not call_id:
            return []
        call_id = str(call_id)
        status, end_reason, recoverable = map_status(d)
        if not status.is_terminal:
            return []
        start, end = _dt(d.get("started_at")), _dt(d.get("end_at"))
        length = d.get("call_length")
        dur = int(float(length) * 60) if length else None
        base = dict(provider=self.name, provider_call_id=call_id, occurred_at=end or datetime.now(timezone.utc),
                    raw={"status": d.get("status")})
        events = [NormalizedEvent(event_id=f"{call_id}:ended",
                                  event_type=EventType.CALL_FAILED if status == CallStatus.FAILED else EventType.CALL_ENDED,
                                  status=status, end_reason=end_reason, recoverable=recoverable, duration_seconds=dur,
                                  failure_reason=d.get("error_message"), started_at=start, ended_at=end,
                                  cost_usd=d.get("price"), recording_url=d.get("recording_url"), **base)]
        transcript = _transcript(d.get("transcripts"))
        if transcript and status == CallStatus.COMPLETED:
            events.append(NormalizedEvent(event_id=f"{call_id}:transcript", event_type=EventType.TRANSCRIPT_AVAILABLE,
                                          transcript=transcript, duration_seconds=dur, summary=d.get("summary"),
                                          end_reason=end_reason, **base))
        return events

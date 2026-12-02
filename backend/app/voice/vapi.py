"""Vapi adapter (adapter-only: implemented from docs, not exercised against the live API).

Docs (verified 2026-12-02): POST /call, GET /call/{id}; server messages `status-update` and
`end-of-call-report`; HMAC credential default: `x-signature` = hex HMAC-SHA256("{x-timestamp}.{body}").
Bearer credential (`Authorization: Bearer <secret>`) and legacy `X-Vapi-Secret` are also accepted.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from app.domain.enums import CallStatus, EventType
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

STATUS_MAP = {"scheduled": CallStatus.QUEUED, "queued": CallStatus.INITIATED, "ringing": CallStatus.RINGING,
              "in-progress": CallStatus.IN_PROGRESS, "forwarding": CallStatus.IN_PROGRESS}


def map_ended_reason(reason: str | None) -> tuple[CallStatus, str | None, bool | None]:
    r = reason or ""
    if r == "customer-busy":
        return CallStatus.BUSY, "busy", True
    if r == "customer-did-not-answer":
        return CallStatus.NO_ANSWER, "no_answer", True
    if r == "voicemail":
        return CallStatus.COMPLETED, "voicemail", None
    if r in ("customer-ended-call", "silence-timed-out"):
        return CallStatus.COMPLETED, "customer_hangup", None
    if r.startswith("assistant-") or r == "exceeded-max-duration":
        return CallStatus.COMPLETED, "agent_hangup", None
    if r == "sip-outbound-unallocated-number":
        return CallStatus.FAILED, "error", False
    if "error" in r or r.startswith("call.") or r.startswith("sip-"):
        return CallStatus.FAILED, "error", True
    return CallStatus.COMPLETED, None, None


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _transcript(messages: Any) -> list[TranscriptTurn] | None:
    if not isinstance(messages, list):
        return None
    turns = []
    for m in messages:
        role = m.get("role")
        if role not in ("assistant", "bot", "user"):
            continue
        text = (m.get("message") or m.get("content") or "").strip()
        if text:
            turns.append(TranscriptTurn(role="customer" if role == "user" else "agent", text=text,
                                        timestamp_ms=int(m["secondsFromStart"] * 1000) if m.get("secondsFromStart") is not None else None))
    return turns or None


class VapiProvider(HttpVoiceProvider):
    name = "vapi"
    is_real = True
    implementation_status = "adapter-only"

    def __init__(self, settings: Any, client=None) -> None:
        super().__init__(settings, client)
        self.base_url = settings.VAPI_BASE_URL

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.VAPI_API_KEY}", "Content-Type": "application/json"}

    def missing_config(self) -> list[str]:
        return [k for k in ("VAPI_API_KEY", "VAPI_ASSISTANT_ID", "VAPI_PHONE_NUMBER_ID", "VAPI_WEBHOOK_SECRET")
                if not getattr(self.settings, k, "")]

    def create_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        self._guard_outbound()
        payload = {
            "assistantId": self.settings.VAPI_ASSISTANT_ID,
            "phoneNumberId": self.settings.VAPI_PHONE_NUMBER_ID,
            "customer": {"number": req.phone_number, "name": req.customer_name},
            "name": f"kpr-call-{req.call_id}",
            "assistantOverrides": {
                "variableValues": {"customer_name": req.customer_name, "company_name": req.company_name,
                                   "agent_name": req.agent_name, "language_mode": req.language_mode.value},
                "metadata": {"call_id": req.call_id, "lead_id": req.lead_id, "campaign_id": req.campaign_id},
            },
        }
        data = self._request("POST", "/call", json=payload)
        if not data.get("id"):
            raise VoiceProviderError("vapi: response missing id", recoverable=True)
        return OutboundCallResult(provider_call_id=data["id"],
                                  status=STATUS_MAP.get(data.get("status", "queued"), CallStatus.INITIATED),
                                  raw={"id": data["id"], "status": data.get("status")})

    def get_call_details(self, provider_call_id: str) -> CallDetails:
        d = self._request("GET", f"/call/{provider_call_id}")
        if d.get("status") == "ended":
            status, end_reason, _ = map_ended_reason(d.get("endedReason"))
        else:
            status, end_reason = STATUS_MAP.get(d.get("status"), CallStatus.INITIATED), None
        start, end = _dt(d.get("startedAt")), _dt(d.get("endedAt"))
        artifact = d.get("artifact") or {}
        return CallDetails(provider_call_id=provider_call_id, status=status,
                           duration_seconds=int((end - start).total_seconds()) if start and end else None,
                           transcript=_transcript(artifact.get("messages")),
                           recording_url=artifact.get("recordingUrl"), started_at=start, ended_at=end,
                           end_reason=end_reason, cost_usd=d.get("cost"))

    def end_call(self, provider_call_id: str) -> None:
        raise VoiceProviderError("vapi: live call control (controlUrl) not implemented", recoverable=False)

    def validate_webhook_signature(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> bool:
        secret = self.settings.VAPI_WEBHOOK_SECRET
        if not secret:
            return False
        h = {k.lower(): v for k, v in headers.items()}
        if h.get("x-signature") and h.get("x-timestamp"):
            ts = h["x-timestamp"]
            try:
                if abs(int(time.time() * 1000) - int(ts)) > 5 * 60 * 1000:
                    return False
            except ValueError:
                return False
            expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
            return constant_time_equals(expected, h["x-signature"])
        auth = h.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return constant_time_equals(auth[7:].strip(), secret)
        if h.get("x-vapi-secret"):
            return constant_time_equals(h["x-vapi-secret"], secret)
        return False

    def parse_webhook(self, body: bytes) -> list[NormalizedEvent]:
        msg = (json.loads(body) or {}).get("message") or {}
        mtype = msg.get("type")
        call = msg.get("call") or {}
        call_id = call.get("id")
        if not call_id:
            return []
        ts = msg.get("timestamp")
        occurred = datetime.fromtimestamp(ts / 1000, tz=timezone.utc) if isinstance(ts, (int, float)) else datetime.now(timezone.utc)
        base = dict(provider=self.name, provider_call_id=call_id, raw={"type": mtype})
        if mtype == "status-update":
            st = msg.get("status")
            if st not in STATUS_MAP:
                return []  # 'ended' is handled by end-of-call-report
            et = {CallStatus.RINGING: EventType.CALL_RINGING, CallStatus.IN_PROGRESS: EventType.CALL_ANSWERED}.get(
                STATUS_MAP[st], EventType.CALL_INITIATED)
            return [NormalizedEvent(event_id=f"{call_id}:status:{st}", event_type=et, status=STATUS_MAP[st],
                                    occurred_at=occurred, **base)]
        if mtype == "end-of-call-report":
            status, end_reason, recoverable = map_ended_reason(msg.get("endedReason"))
            start, end = _dt(msg.get("startedAt")), _dt(msg.get("endedAt"))
            artifact = msg.get("artifact") or {}
            dur = int((end - start).total_seconds()) if start and end else None
            events = [NormalizedEvent(
                event_id=f"{call_id}:end-of-call-report",
                event_type=EventType.CALL_FAILED if status == CallStatus.FAILED else EventType.CALL_ENDED,
                status=status, end_reason=end_reason, recoverable=recoverable, duration_seconds=dur,
                failure_reason=msg.get("endedReason") if status == CallStatus.FAILED else None,
                started_at=start, ended_at=end, cost_usd=msg.get("cost"),
                recording_url=artifact.get("recordingUrl"), occurred_at=end or occurred, **base)]
            transcript = _transcript(artifact.get("messages"))
            if transcript and status == CallStatus.COMPLETED:
                summary = (msg.get("analysis") or {}).get("summary")
                events.append(NormalizedEvent(event_id=f"{call_id}:transcript", event_type=EventType.TRANSCRIPT_AVAILABLE,
                                              transcript=transcript, duration_seconds=dur, summary=summary,
                                              end_reason=end_reason, occurred_at=end or occurred, **base))
            return events
        return []

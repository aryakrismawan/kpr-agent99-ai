"""Retell AI adapter (PRIMARY provider).

Implemented against Retell's public docs (verified 2026-12-02):
  POST /v2/create-phone-call, GET /v2/get-call/{call_id}
  Webhooks: call_started / call_ended / call_analyzed, header `x-retell-signature: v=<ms>,d=<hex>`,
  d = HMAC-SHA256(raw_body + timestamp, key=API key), 5-minute tolerance.
Not yet tested against the live API (requires credentials + an imported Indonesian number).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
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

SIG_RE = re.compile(r"v=(\d+),d=(.*)")
TOLERANCE_MS = 5 * 60 * 1000

# disconnection_reason -> (CallStatus, normalized end_reason, recoverable)
_COMPLETED = {
    "user_hangup": "customer_hangup", "agent_hangup": "agent_hangup", "call_transfer": "agent_hangup",
    "voicemail_reached": "voicemail", "ivr_reached": "voicemail", "inactivity": "customer_hangup",
    "max_duration_reached": "agent_hangup", "user_requested_dnc": "agent_hangup",
    "user_requested_callback": "agent_hangup", "transfer_bridged": "agent_hangup",
    "transfer_cancelled": "agent_hangup", "call_take_over": "agent_hangup",
}
_NON_RECOVERABLE = {"invalid_destination", "telephony_provider_permission_denied", "marked_as_spam",
                    "network_blocked", "no_valid_payment", "credit_exhausted", "budget_reached", "scam_detected"}


def map_disconnection(reason: str | None) -> tuple[CallStatus, str | None, bool | None]:
    if not reason:
        return CallStatus.COMPLETED, None, None
    if reason == "dial_no_answer":
        return CallStatus.NO_ANSWER, "no_answer", True
    if reason in ("dial_busy", "user_declined"):
        return CallStatus.BUSY, "busy", True
    if reason == "manual_stopped":
        return CallStatus.CANCELED, "agent_hangup", False
    if reason in _COMPLETED:
        return CallStatus.COMPLETED, _COMPLETED[reason], None
    if reason in _NON_RECOVERABLE:
        return CallStatus.FAILED, "error", False
    return CallStatus.FAILED, "error", True  # dial_failed, error_*, sip_routing_error, concurrency...


def _ts(ms: Any) -> datetime | None:
    if ms in (None, ""):
        return None
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)


def _transcript(call: dict) -> list[TranscriptTurn] | None:
    obj = call.get("transcript_object")
    if isinstance(obj, list) and obj:
        turns = []
        for u in obj:
            role = "agent" if u.get("role") == "agent" else "customer"
            words = u.get("words") or []
            ts = int(float(words[0].get("start", 0)) * 1000) if words and isinstance(words[0], dict) else None
            text = (u.get("content") or "").strip()
            if text:
                turns.append(TranscriptTurn(role=role, text=text, timestamp_ms=ts))
        return turns or None
    raw = call.get("transcript")
    if isinstance(raw, str) and raw.strip():
        turns = []
        for line in raw.splitlines():
            m = re.match(r"\s*(Agent|User)\s*:\s*(.*)", line)
            if m and m.group(2).strip():
                turns.append(TranscriptTurn(role="agent" if m.group(1) == "Agent" else "customer", text=m.group(2).strip()))
        return turns or None
    return None


def _cost(call: dict) -> float | None:
    cc = call.get("call_cost")
    if isinstance(cc, dict) and cc.get("combined_cost") is not None:
        # Retell reports combined_cost in cents (UNVERIFIED — confirm with a live call).
        return round(float(cc["combined_cost"]) / 100, 4)
    return None


class RetellProvider(HttpVoiceProvider):
    name = "retell"
    is_real = True
    implementation_status = "full"

    def __init__(self, settings: Any, client=None) -> None:
        super().__init__(settings, client)
        self.base_url = settings.RETELL_BASE_URL

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.RETELL_API_KEY}", "Content-Type": "application/json"}

    def missing_config(self) -> list[str]:
        s = self.settings
        return [k for k in ("RETELL_API_KEY", "RETELL_AGENT_ID", "RETELL_FROM_NUMBER") if not getattr(s, k, "")]

    @property
    def _webhook_key(self) -> str:
        return self.settings.RETELL_WEBHOOK_SECRET or self.settings.RETELL_API_KEY

    # ------------------------------------------------------------------ outbound
    def create_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        self._guard_outbound()
        payload = {
            "from_number": self.settings.RETELL_FROM_NUMBER,
            "to_number": req.phone_number,
            "override_agent_id": self.settings.RETELL_AGENT_ID,
            "idempotency_key": f"kpr-call-{req.call_id}",
            "metadata": {"call_id": req.call_id, "lead_id": req.lead_id, "campaign_id": req.campaign_id},
            "retell_llm_dynamic_variables": {
                "customer_name": req.customer_name,
                "company_name": req.company_name,
                "agent_name": req.agent_name,
                "language_mode": req.language_mode.value,
            },
        }
        data = self._request("POST", "/v2/create-phone-call", json=payload)
        call_id = data.get("call_id")
        if not call_id:
            raise VoiceProviderError("retell: response missing call_id", recoverable=True)
        status = {"registered": CallStatus.INITIATED, "ongoing": CallStatus.IN_PROGRESS,
                  "error": CallStatus.FAILED, "not_connected": CallStatus.FAILED}.get(
            data.get("call_status", "registered"), CallStatus.INITIATED)
        return OutboundCallResult(provider_call_id=call_id, status=status,
                                  raw={k: data.get(k) for k in ("call_id", "call_status", "agent_id")})

    def get_call_details(self, provider_call_id: str) -> CallDetails:
        call = self._request("GET", f"/v2/get-call/{provider_call_id}")
        cs = call.get("call_status")
        if cs == "ended":
            status, end_reason, _ = map_disconnection(call.get("disconnection_reason"))
        else:
            status = {"registered": CallStatus.INITIATED, "ongoing": CallStatus.IN_PROGRESS,
                      "error": CallStatus.FAILED, "not_connected": CallStatus.FAILED}.get(cs, CallStatus.INITIATED)
            end_reason = None
        start, end = _ts(call.get("start_timestamp")), _ts(call.get("end_timestamp"))
        duration = call.get("duration_ms")
        return CallDetails(
            provider_call_id=provider_call_id, status=status,
            duration_seconds=int(duration / 1000) if duration else (int((end - start).total_seconds()) if start and end else None),
            transcript=_transcript(call), recording_url=call.get("recording_url"),
            started_at=start, ended_at=end, end_reason=end_reason, cost_usd=_cost(call),
        )

    def end_call(self, provider_call_id: str) -> None:
        raise VoiceProviderError("retell: no documented API to end an in-progress call", recoverable=False)

    # ------------------------------------------------------------------ webhooks
    def validate_webhook_signature(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> bool:
        key = self._webhook_key
        sig = {k.lower(): v for k, v in headers.items()}.get("x-retell-signature", "")
        m = SIG_RE.fullmatch(sig.strip())
        if not key or not m:
            return False
        ts, digest = m.group(1), m.group(2)
        if abs(int(time.time() * 1000) - int(ts)) > TOLERANCE_MS:
            return False
        expected = hmac.new(key.encode(), body + ts.encode(), hashlib.sha256).hexdigest()
        return constant_time_equals(expected, digest)

    def parse_webhook(self, body: bytes) -> list[NormalizedEvent]:
        data = json.loads(body)
        event = data.get("event")
        call = data.get("call") or {}
        call_id = call.get("call_id")
        if not event or not call_id:
            return []
        start, end = _ts(call.get("start_timestamp")), _ts(call.get("end_timestamp"))
        occurred = end or start or datetime.now(timezone.utc)
        base = dict(provider=self.name, provider_call_id=call_id, occurred_at=occurred,
                    raw={"event": event, "disconnection_reason": call.get("disconnection_reason")})
        if event == "call_started":
            return [NormalizedEvent(event_id=f"{call_id}:call_started", event_type=EventType.CALL_ANSWERED,
                                    status=CallStatus.IN_PROGRESS, started_at=start, **base)]
        if event in ("call_ended", "call_analyzed"):
            status, end_reason, recoverable = map_disconnection(call.get("disconnection_reason"))
            analysis = call.get("call_analysis") or {}
            if analysis.get("in_voicemail"):
                end_reason = "voicemail"
            duration = call.get("duration_ms")
            dur_s = int(duration / 1000) if duration else (int((end - start).total_seconds()) if start and end else None)
            transcript = _transcript(call)
            events = []
            if event == "call_ended":
                events.append(NormalizedEvent(
                    event_id=f"{call_id}:call_ended",
                    event_type=EventType.CALL_FAILED if status == CallStatus.FAILED else EventType.CALL_ENDED,
                    status=status, end_reason=end_reason, recoverable=recoverable,
                    failure_reason=call.get("disconnection_reason") if status == CallStatus.FAILED else None,
                    duration_seconds=dur_s, started_at=start, ended_at=end, cost_usd=_cost(call),
                    recording_url=call.get("recording_url"), **base))
            if transcript and status == CallStatus.COMPLETED:
                events.append(NormalizedEvent(
                    event_id=f"{call_id}:{event}:transcript", event_type=EventType.TRANSCRIPT_AVAILABLE,
                    transcript=transcript, duration_seconds=dur_s, summary=analysis.get("call_summary"),
                    end_reason=end_reason, **base))
            if call.get("recording_url") and event == "call_analyzed":
                events.append(NormalizedEvent(event_id=f"{call_id}:recording", event_type=EventType.RECORDING_AVAILABLE,
                                              recording_url=call.get("recording_url"), **base))
            return events
        return []  # transcript_updated, transfer_* : not needed

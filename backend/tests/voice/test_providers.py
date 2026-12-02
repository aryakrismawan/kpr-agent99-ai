"""Provider adapters: mock lifecycle, real-call guard, Retell/Vapi/Bland request shapes, webhook
signatures and event normalization. HTTP is intercepted by respx: nothing leaves the machine."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx
import pytest
import respx

from app.core.config import Settings
from app.domain.enums import CallStatus, EventType, LanguageMode
from app.voice.base import (
    InvalidWebhookError,
    OutboundCallRequest,
    ProviderNotConfiguredError,
    RealCallsDisabledError,
    VoiceProviderError,
)
from app.voice.bland import BlandProvider
from app.voice.factory import get_voice_provider, list_provider_statuses
from app.voice.mock import MockProvider, pick_scenario
from app.voice.mock_scenarios import DEFAULT_DISTRIBUTION, MOCK_SCENARIOS
from app.voice.retell import RetellProvider, map_disconnection
from app.voice.vapi import VapiProvider


def req(**kw) -> OutboundCallRequest:
    base = dict(call_id=42, lead_id=7, campaign_id=3, phone_number="+6281234567890", customer_name="Budi",
                language_mode=LanguageMode.AUTO, company_name="Acme Advisory", agent_name="Sari")
    base.update(kw)
    return OutboundCallRequest(**base)


def settings(**kw) -> Settings:
    return Settings(**kw)


# ----------------------------------------------------------------------------- factory / guard
def test_factory_defaults_to_mock_and_lists_status():
    s = settings()
    assert isinstance(get_voice_provider(None, s), MockProvider)
    statuses = {p["name"]: p for p in list_provider_statuses(s)}
    assert statuses["mock"]["selected"] and statuses["mock"]["configured"]
    assert statuses["retell"]["configured"] is False
    assert "RETELL_API_KEY" in statuses["retell"]["missing"]
    with pytest.raises(ValueError):
        get_voice_provider("twilio", s)


@pytest.mark.parametrize("cls", [RetellProvider, VapiProvider, BlandProvider])
@respx.mock(assert_all_mocked=True)
def test_real_providers_refuse_to_dial_when_real_calls_disabled(cls):
    s = settings(ALLOW_REAL_CALLS=False, RETELL_API_KEY="k", RETELL_AGENT_ID="a", RETELL_FROM_NUMBER="+6221000",
                 VAPI_API_KEY="k", VAPI_ASSISTANT_ID="a", VAPI_PHONE_NUMBER_ID="p", VAPI_WEBHOOK_SECRET="s",
                 BLAND_API_KEY="k", BLAND_FROM_NUMBER="+6221000", BLAND_WEBHOOK_SECRET="s")
    with pytest.raises(RealCallsDisabledError):
        cls(s).create_outbound_call(req())
    assert respx.calls.call_count == 0  # no HTTP request was even attempted


def test_real_provider_refuses_when_not_configured():
    with pytest.raises(ProviderNotConfiguredError):
        RetellProvider(settings(ALLOW_REAL_CALLS=True)).create_outbound_call(req())


# ----------------------------------------------------------------------------- mock
def test_mock_scenario_selection_is_deterministic_and_explicit_wins():
    assert pick_scenario("+6281111111111").name == pick_scenario("+6281111111111").name
    assert pick_scenario("+6281111111111", "busy").name == "busy"
    assert {n for n, _ in DEFAULT_DISTRIBUTION} <= set(MOCK_SCENARIOS)


@pytest.mark.parametrize("scenario,final_status", [
    ("highly_interested", CallStatus.COMPLETED), ("no_answer", CallStatus.NO_ANSWER), ("busy", CallStatus.BUSY),
    ("failed_recoverable", CallStatus.FAILED), ("voicemail", CallStatus.COMPLETED),
])
def test_mock_lifecycle_events(scenario, final_status):
    p = MockProvider(settings())
    r = p.create_outbound_call(req(metadata={"mock_scenario": scenario}))
    assert r.provider_call_id.startswith("mock_42_") and r.status == CallStatus.INITIATED
    events = p.simulate_call(r.provider_call_id)
    assert events[0].event_type == EventType.CALL_INITIATED
    terminal = [e for e in events if e.status and e.status.is_terminal]
    assert terminal and terminal[-1].status == final_status
    assert len({e.event_id for e in events}) == len(events)  # unique, stable event ids
    if scenario == "highly_interested":
        tr = [e for e in events if e.event_type == EventType.TRANSCRIPT_AVAILABLE][0].transcript
        assert tr[0].role == "agent" and len(tr) > 10
        assert p.get_call_details(r.provider_call_id).status == CallStatus.COMPLETED


def test_mock_rejects_non_e164():
    with pytest.raises(VoiceProviderError):
        MockProvider(settings()).create_outbound_call(req(phone_number="0812345"))


def test_mock_webhook_signature_roundtrip_and_tamper_detection():
    p = MockProvider(settings(MOCK_WEBHOOK_SECRET="abc"))
    r = p.create_outbound_call(req())
    ev = p.simulate_call(r.provider_call_id)[0]
    body, headers = p.build_signed_webhook(ev)
    assert p.handle_webhook(body, headers)[0].event_id == ev.event_id
    with pytest.raises(InvalidWebhookError):
        p.handle_webhook(body.replace(b"mock", b"m0ck"), headers)
    with pytest.raises(InvalidWebhookError):
        p.handle_webhook(body, {})
    other = MockProvider(settings(MOCK_WEBHOOK_SECRET="different"))
    with pytest.raises(InvalidWebhookError):
        other.handle_webhook(body, headers)


# ----------------------------------------------------------------------------- retell
RETELL_ENV = dict(ALLOW_REAL_CALLS=True, RETELL_API_KEY="key_test", RETELL_AGENT_ID="agent_123",
                  RETELL_FROM_NUMBER="+622150000000")


@respx.mock
def test_retell_create_call_request_shape():
    route = respx.post("https://api.retellai.com/v2/create-phone-call").mock(
        return_value=httpx.Response(201, json={"call_id": "call_abc", "call_status": "registered", "agent_id": "agent_123"}))
    r = RetellProvider(settings(**RETELL_ENV)).create_outbound_call(req())
    assert r.provider_call_id == "call_abc" and r.status == CallStatus.INITIATED
    sent = json.loads(route.calls[0].request.content)
    assert sent["to_number"] == "+6281234567890" and sent["from_number"] == "+622150000000"
    assert sent["override_agent_id"] == "agent_123" and sent["idempotency_key"] == "kpr-call-42"
    assert sent["retell_llm_dynamic_variables"]["customer_name"] == "Budi"
    assert route.calls[0].request.headers["authorization"] == "Bearer key_test"


@respx.mock
@pytest.mark.parametrize("code,recoverable", [(429, True), (500, True), (400, False), (401, False)])
def test_retell_http_errors_map_to_recoverability(code, recoverable):
    respx.post("https://api.retellai.com/v2/create-phone-call").mock(return_value=httpx.Response(code, text="err"))
    with pytest.raises(VoiceProviderError) as ei:
        RetellProvider(settings(**RETELL_ENV)).create_outbound_call(req())
    assert ei.value.recoverable is recoverable


@respx.mock
def test_retell_timeout_is_recoverable():
    respx.post("https://api.retellai.com/v2/create-phone-call").mock(side_effect=httpx.ConnectTimeout("t"))
    with pytest.raises(VoiceProviderError) as ei:
        RetellProvider(settings(**RETELL_ENV)).create_outbound_call(req())
    assert ei.value.recoverable


def retell_sign(body: bytes, key: str, ts_ms: int | None = None) -> str:
    ts = str(ts_ms if ts_ms is not None else int(time.time() * 1000))
    return f"v={ts},d={hmac.new(key.encode(), body + ts.encode(), hashlib.sha256).hexdigest()}"


def retell_payload(event: str, **call) -> bytes:
    base = {"call_id": "call_abc", "call_status": "ended", "start_timestamp": 1_764_640_000_000,
            "end_timestamp": 1_764_640_090_000, "duration_ms": 90_000}
    base.update(call)
    return json.dumps({"event": event, "call": base}).encode()


def test_retell_webhook_signature_validation():
    p = RetellProvider(settings(**RETELL_ENV))
    body = retell_payload("call_started")
    assert p.validate_webhook_signature(body, {"X-Retell-Signature": retell_sign(body, "key_test")})
    assert not p.validate_webhook_signature(body, {"x-retell-signature": retell_sign(body, "wrong")})
    assert not p.validate_webhook_signature(body + b" ", {"x-retell-signature": retell_sign(body, "key_test")})
    stale = int(time.time() * 1000) - 10 * 60 * 1000
    assert not p.validate_webhook_signature(body, {"x-retell-signature": retell_sign(body, "key_test", stale)})
    assert not p.validate_webhook_signature(body, {})


def test_retell_webhook_normalization():
    p = RetellProvider(settings(**RETELL_ENV))
    started = p.parse_webhook(retell_payload("call_started", call_status="ongoing"))
    assert started[0].event_type == EventType.CALL_ANSWERED and started[0].status == CallStatus.IN_PROGRESS

    ended = p.parse_webhook(retell_payload(
        "call_ended", disconnection_reason="user_hangup",
        transcript_object=[{"role": "agent", "content": "Halo"}, {"role": "user", "content": "Ya"}]))
    types = [e.event_type for e in ended]
    assert types == [EventType.CALL_ENDED, EventType.TRANSCRIPT_AVAILABLE]
    assert ended[0].status == CallStatus.COMPLETED and ended[0].duration_seconds == 90
    assert [t.role for t in ended[1].transcript] == ["agent", "customer"]

    no_answer = p.parse_webhook(retell_payload("call_ended", disconnection_reason="dial_no_answer"))
    assert no_answer[0].status == CallStatus.NO_ANSWER and len(no_answer) == 1

    assert p.parse_webhook(b'{"event": "transcript_updated", "call": {"call_id": "x"}}') == []


@pytest.mark.parametrize("reason,status,recoverable", [
    ("dial_no_answer", CallStatus.NO_ANSWER, True), ("dial_busy", CallStatus.BUSY, True),
    ("voicemail_reached", CallStatus.COMPLETED, None), ("invalid_destination", CallStatus.FAILED, False),
    ("dial_failed", CallStatus.FAILED, True), (None, CallStatus.COMPLETED, None),
])
def test_retell_disconnection_mapping(reason, status, recoverable):
    s, _, rec = map_disconnection(reason)
    assert (s, rec) == (status, recoverable)


def test_retell_end_call_is_explicitly_unsupported():
    with pytest.raises(VoiceProviderError):
        RetellProvider(settings(**RETELL_ENV)).end_call("call_abc")


# ----------------------------------------------------------------------------- vapi
VAPI_ENV = dict(ALLOW_REAL_CALLS=True, VAPI_API_KEY="vk", VAPI_ASSISTANT_ID="asst", VAPI_PHONE_NUMBER_ID="pn",
                VAPI_WEBHOOK_SECRET="whsec")


@respx.mock
def test_vapi_create_call_request_shape():
    route = respx.post("https://api.vapi.ai/call").mock(return_value=httpx.Response(201, json={"id": "v1", "status": "queued"}))
    r = VapiProvider(settings(**VAPI_ENV)).create_outbound_call(req())
    assert r.provider_call_id == "v1"
    sent = json.loads(route.calls[0].request.content)
    assert sent["customer"]["number"] == "+6281234567890" and sent["assistantId"] == "asst"
    assert sent["assistantOverrides"]["variableValues"]["agent_name"] == "Sari"


def test_vapi_webhook_auth_modes():
    p = VapiProvider(settings(**VAPI_ENV))
    body = b'{"message": {"type": "status-update", "status": "ringing", "call": {"id": "v1"}}}'
    ts = str(int(time.time() * 1000))
    sig = hmac.new(b"whsec", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert p.validate_webhook_signature(body, {"x-signature": sig, "x-timestamp": ts})
    assert not p.validate_webhook_signature(body, {"x-signature": "00" * 32, "x-timestamp": ts})
    assert p.validate_webhook_signature(body, {"Authorization": "Bearer whsec"})
    assert p.validate_webhook_signature(body, {"X-Vapi-Secret": "whsec"})
    assert not p.validate_webhook_signature(body, {"X-Vapi-Secret": "nope"})
    assert not VapiProvider(settings()).validate_webhook_signature(body, {"X-Vapi-Secret": ""})


def test_vapi_end_of_call_report_normalization():
    p = VapiProvider(settings(**VAPI_ENV))
    body = json.dumps({"message": {
        "type": "end-of-call-report", "endedReason": "customer-ended-call", "cost": 0.21,
        "startedAt": "2026-12-02T03:00:00Z", "endedAt": "2026-12-02T03:02:00Z", "call": {"id": "v1"},
        "artifact": {"messages": [{"role": "assistant", "message": "Halo"}, {"role": "user", "message": "Ya"}]},
        "analysis": {"summary": "short"}}}).encode()
    evs = p.parse_webhook(body)
    assert evs[0].status == CallStatus.COMPLETED and evs[0].duration_seconds == 120 and evs[0].cost_usd == 0.21
    assert evs[1].event_type == EventType.TRANSCRIPT_AVAILABLE and evs[1].summary == "short"
    busy = p.parse_webhook(json.dumps({"message": {"type": "end-of-call-report", "endedReason": "customer-busy",
                                                   "call": {"id": "v2"}}}).encode())
    assert busy[0].status == CallStatus.BUSY


# ----------------------------------------------------------------------------- bland
def test_bland_webhook_requires_shared_token():
    p = BlandProvider(settings(BLAND_WEBHOOK_SECRET="tok"))
    assert p.validate_webhook_signature(b"{}", {}, {"token": "tok"})
    assert not p.validate_webhook_signature(b"{}", {}, {"token": "bad"})
    assert not p.validate_webhook_signature(b"{}", {}, {})
    assert not BlandProvider(settings()).validate_webhook_signature(b"{}", {}, {"token": ""})

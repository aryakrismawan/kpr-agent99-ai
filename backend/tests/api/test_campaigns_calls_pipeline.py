"""Campaign lifecycle, manual calls, webhook pipeline (signatures, duplicates, out-of-order), scheduler
(daily limit, concurrency, window, retries), DNC enforcement, qualification side effects, analytics."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.domain.enums import (
    CallbackType,
    CallOutcome,
    CallStatus,
    CampaignLeadStatus,
    CampaignStatus,
    ConsentStatus,
    ConsentType,
    EventType,
    LeadCategory,
    UserRole,
)
from app.models import Call, Callback, Campaign, CampaignLead, ConsentRecord, Lead, LeadQualification, WebhookEvent
from app.services.calls import create_call, initiate_call
from app.services.compliance import record_consent
from app.services.demo import run_simulation
from app.services.scheduler import run_tick, select_calls
from app.voice.base import NormalizedEvent, TranscriptTurn
from app.voice.mock import MockProvider


def cl_for(db, campaign_id, lead_id) -> CampaignLead:
    db.expire_all()
    return db.scalar(select(CampaignLead).where(CampaignLead.campaign_id == campaign_id, CampaignLead.lead_id == lead_id))


def calls_for(db, lead_id) -> list[Call]:
    db.expire_all()
    return list(db.scalars(select(Call).where(Call.lead_id == lead_id).order_by(Call.id)).unique())


# ----------------------------------------------------------------------------- campaigns
def test_campaign_lifecycle_via_api(client, auth, lead_factory):
    eligible = lead_factory()
    pending = lead_factory(consent=False)
    h = auth()
    c = client.post("/api/v1/campaigns", headers=h, json={"campaign_name": "Pilot", "daily_call_limit": 50,
                                                          "calling_days": [0, 1, 2, 3, 4]}).json()
    assert c["status"] == "DRAFT" and c["daily_call_limit"] == 50 and c["provider"] == "mock"
    assert client.post(f"/api/v1/campaigns/{c['id']}/start", headers=h).status_code == 409  # no eligible leads
    r = client.post(f"/api/v1/campaigns/{c['id']}/leads", headers=h,
                    json={"lead_ids": [eligible.id, pending.id, 9999]}).json()
    assert r["assigned"] == 1
    assert {s["reason"] for s in r["skipped"]} == {"pending_consent", "not_found"}
    assert client.post(f"/api/v1/campaigns/{c['id']}/start", headers=h).json()["status"] == "ACTIVE"
    assert client.post(f"/api/v1/campaigns/{c['id']}/pause", headers=h).json()["status"] == "PAUSED"
    assert client.post(f"/api/v1/campaigns/{c['id']}/start", headers=h).json()["status"] == "ACTIVE"
    assert client.post(f"/api/v1/campaigns/{c['id']}/stop", headers=h).json()["status"] == "STOPPED"
    assert client.post(f"/api/v1/campaigns/{c['id']}/explode", headers=h).status_code in (404, 405)


def test_campaign_validation(client, auth):
    h = auth()
    bad = [{"campaign_name": "x", "calling_start_time": "18:00", "calling_end_time": "09:00"},
           {"campaign_name": "x", "timezone": "Mars/Base"},
           {"campaign_name": "x", "calling_days": [7]},
           {"campaign_name": "x", "daily_call_limit": 0}]
    for body in bad:
        assert client.post("/api/v1/campaigns", headers=h, json=body).status_code == 422, body


def test_real_provider_campaign_cannot_start_without_authorization(client, auth, lead_factory):
    lead = lead_factory()
    h = auth()
    c = client.post("/api/v1/campaigns", headers=h, json={"campaign_name": "Live", "provider": "retell"}).json()
    client.post(f"/api/v1/campaigns/{c['id']}/leads", headers=h, json={"lead_ids": [lead.id]})
    r = client.post(f"/api/v1/campaigns/{c['id']}/start", headers=h)
    assert r.status_code == 409 and "ALLOW_REAL_CALLS" in r.json()["detail"]


# ----------------------------------------------------------------------------- manual call, end-to-end
def test_manual_mock_call_runs_full_pipeline(client, auth, lead_factory, db):
    lead = lead_factory("highly_interested", name="Budi Santoso")
    h = auth()
    r = client.post("/api/v1/calls", headers=h, json={"lead_id": lead.id, "ignore_window": True})
    assert r.status_code == 201, r.text
    call_id = r.json()["id"]
    detail = client.get(f"/api/v1/calls/{call_id}", headers=h).json()
    assert detail["call_status"] == "COMPLETED"
    assert detail["call_outcome"] == "QUALIFIED_LEAD"
    assert detail["transcript"][0]["role"] == "agent" and "AI" in detail["transcript"][0]["text"]
    assert detail["extracted_data"]["mortgage_bank"] == "BCA"
    assert detail["estimated_cost_usd"] > 0 and detail["call_duration"] > 0

    db.expire_all()
    ld = db.get(Lead, lead.id)
    assert ld.lead_category == LeadCategory.HOT and ld.lead_score == 100
    assert ld.monthly_installment == 6_500_000 and ld.follow_up_consent is True
    cb = db.scalar(select(Callback).where(Callback.lead_id == lead.id))
    assert cb.callback_type == CallbackType.HUMAN_CONSULTATION and cb.call_id == call_id
    fu = db.scalar(select(ConsentRecord).where(ConsentRecord.lead_id == lead.id,
                                               ConsentRecord.consent_type == ConsentType.FOLLOW_UP_CONTACT))
    assert fu and fu.consent_status == ConsentStatus.GRANTED and fu.call_id == call_id

    q = client.get("/api/v1/qualified-leads", headers=auth(UserRole.SALES_AGENT)).json()
    assert q["total"] == 1 and q["items"][0]["next_callback"]["callback_type"] == "HUMAN_CONSULTATION"


def test_manual_call_rejected_for_ineligible_lead(client, auth, lead_factory):
    lead = lead_factory(consent=False)
    r = client.post("/api/v1/calls", headers=auth(), json={"lead_id": lead.id, "ignore_window": True})
    assert r.status_code == 409 and "PENDING_CONSENT" in r.json()["detail"]


def test_consent_revoked_after_queueing_cancels_at_dial_time(db, lead_factory, campaign_factory):
    lead = lead_factory("interested")
    camp = campaign_factory([lead])
    ids, _ = select_calls(db, campaign_id=camp.id, ignore_window=True)
    db.commit()
    record_consent(db, db.get(Lead, lead.id), ConsentType.TELEMARKETING_CALL, ConsentStatus.REVOKED, "customer email")
    db.commit()
    initiate_call(ids[0])
    call = calls_for(db, lead.id)[0]
    assert call.call_status == CallStatus.CANCELED and call.provider_call_id is None
    assert cl_for(db, camp.id, lead.id).status == CampaignLeadStatus.EXCLUDED


# ----------------------------------------------------------------------------- webhooks
def _queued_call(db, lead) -> Call:
    call = create_call(db, db.get(Lead, lead.id), None, None, provider="mock")
    call.provider_call_id = f"mock_{call.id}_test"
    call.call_status = CallStatus.INITIATED
    db.commit()
    return call


def _post(client, ev: NormalizedEvent, secret_ok: bool = True):
    p = MockProvider(get_settings())
    body, headers = p.build_signed_webhook(ev)
    if not secret_ok:
        headers["X-Mock-Signature"] = "0" * 64
    return client.post("/api/v1/webhooks/mock", content=body, headers=headers)


def _ev(call: Call, et: EventType, at: datetime, **kw) -> NormalizedEvent:
    return NormalizedEvent(provider="mock", event_id=f"{call.provider_call_id}:{et.value}", event_type=et,
                           provider_call_id=call.provider_call_id, occurred_at=at, **kw)


TRANSCRIPT = [TranscriptTurn(role="agent", text="Apakah Bapak/Ibu saat ini masih memiliki KPR yang aktif?"),
              TranscriptTurn(role="customer", text="Iya, masih ada KPR di BCA.")]


def test_webhook_signature_rejected(client, lead_factory, db):
    call = _queued_call(db, lead_factory())
    r = _post(client, _ev(call, EventType.CALL_RINGING, utcnow(), status=CallStatus.RINGING), secret_ok=False)
    assert r.status_code == 401
    assert client.post("/api/v1/webhooks/mock", content=b"{}").status_code == 401
    assert client.post("/api/v1/webhooks/unknown", content=b"{}").status_code == 404
    db.expire_all()
    assert db.get(Call, call.id).call_status == CallStatus.INITIATED


def test_duplicate_webhook_is_idempotent(client, lead_factory, db):
    call = _queued_call(db, lead_factory())
    now = utcnow()
    ended = _ev(call, EventType.CALL_ENDED, now, status=CallStatus.COMPLETED, started_at=now - timedelta(seconds=60),
                ended_at=now, duration_seconds=60)
    tr = _ev(call, EventType.TRANSCRIPT_AVAILABLE, now, transcript=TRANSCRIPT)
    assert _post(client, ended).json()["status"] == "processed"
    assert _post(client, tr).json()["status"] == "processed"
    assert _post(client, tr).json()["status"] == "duplicate"
    assert _post(client, ended).json()["status"] == "duplicate"
    assert db.scalar(select(func.count(LeadQualification.id)).where(LeadQualification.call_id == call.id)) == 1
    assert db.scalar(select(func.count(WebhookEvent.id))) == 2


def test_out_of_order_events_never_regress_status(client, lead_factory, db):
    call = _queued_call(db, lead_factory())
    now = utcnow()
    # transcript first, then ended, then a late "ringing"
    _post(client, _ev(call, EventType.TRANSCRIPT_AVAILABLE, now + timedelta(seconds=5), transcript=TRANSCRIPT))
    db.expire_all()
    assert db.get(Call, call.id).call_status == CallStatus.INITIATED and db.get(Call, call.id).transcript
    _post(client, _ev(call, EventType.CALL_ENDED, now, status=CallStatus.COMPLETED, ended_at=now, duration_seconds=30))
    _post(client, _ev(call, EventType.CALL_RINGING, now - timedelta(seconds=40), status=CallStatus.RINGING))
    db.expire_all()
    c = db.get(Call, call.id)
    assert c.call_status == CallStatus.COMPLETED
    assert c.disposition_applied and c.call_outcome != CallOutcome.PENDING
    assert c.last_event_at.replace(tzinfo=timezone.utc) >= (now + timedelta(seconds=5)).replace(microsecond=0) - timedelta(seconds=1)


def test_finalize_waits_for_transcript(client, lead_factory, db):
    call = _queued_call(db, lead_factory())
    now = utcnow()
    _post(client, _ev(call, EventType.CALL_ENDED, now, status=CallStatus.COMPLETED, ended_at=now, duration_seconds=30))
    db.expire_all()
    assert db.get(Call, call.id).disposition_applied is False
    _post(client, _ev(call, EventType.TRANSCRIPT_AVAILABLE, now, transcript=TRANSCRIPT))
    db.expire_all()
    c = db.get(Call, call.id)
    assert c.disposition_applied and c.lead.mortgage_status.value == "ACTIVE_MORTGAGE"


def test_webhook_for_unknown_call_can_be_retried(client, lead_factory, db):
    call = _queued_call(db, lead_factory())
    real_id = call.provider_call_id
    call.provider_call_id = None
    db.commit()
    ev = NormalizedEvent(provider="mock", event_id=f"{real_id}:x", event_type=EventType.CALL_RINGING,
                         provider_call_id=real_id, occurred_at=utcnow(), status=CallStatus.RINGING)
    assert _post(client, ev).json()["status"] == "ignored"
    call = db.get(Call, call.id)
    call.provider_call_id = real_id
    db.commit()
    assert _post(client, ev).json()["status"] == "processed"  # provider retry is not swallowed as duplicate


# ----------------------------------------------------------------------------- scheduler
def test_daily_limit_enforced(db, lead_factory, campaign_factory):
    leads = [lead_factory("no_answer") for _ in range(5)]
    camp = campaign_factory(leads, daily_call_limit=3)
    first = run_tick(campaign_id=camp.id, ignore_window=True)
    assert first["queued"] == 3
    second = run_tick(campaign_id=camp.id, ignore_window=True)
    assert second["queued"] == 0 and second["skipped"].get("daily_limit_reached") == 1


def test_concurrency_limit(db, lead_factory, campaign_factory):
    leads = [lead_factory("interested") for _ in range(5)]
    camp = campaign_factory(leads, max_concurrent_calls=2)
    ids, _ = select_calls(db, campaign_id=camp.id, ignore_window=True)
    db.commit()
    assert len(ids) == 2  # QUEUED rows count as active
    ids2, skipped = select_calls(db, campaign_id=camp.id, ignore_window=True)
    assert ids2 == [] and skipped["concurrency_full"] == 1


def test_calling_window_enforced(db, lead_factory, campaign_factory):
    camp = campaign_factory([lead_factory()])
    sunday_evening = datetime(2026, 12, 6, 13, 0, tzinfo=timezone.utc)  # Sunday 20:00 WIB
    ids, skipped = select_calls(db, sunday_evening, campaign_id=camp.id)
    assert ids == [] and skipped["outside_calling_window"] == 1
    weekday_morning = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)  # Wednesday 10:00 WIB
    ids, _ = select_calls(db, weekday_morning, campaign_id=camp.id)
    assert len(ids) == 1


def test_no_answer_retries_until_max_then_done(db, lead_factory, campaign_factory):
    lead = lead_factory("no_answer")
    camp = campaign_factory([lead], max_retries=2)
    t = utcnow()
    for i in range(6):
        run_tick(t + timedelta(days=3 * i), campaign_id=camp.id, ignore_window=True)
        cl = cl_for(db, camp.id, lead.id)
        if i < 2:
            assert cl.status == CampaignLeadStatus.RETRY_SCHEDULED and cl.next_attempt_at is not None
    assert len(calls_for(db, lead.id)) == 3  # 1 attempt + 2 retries
    assert cl_for(db, camp.id, lead.id).status == CampaignLeadStatus.DONE
    db.expire_all()
    assert db.get(Campaign, camp.id).status == CampaignStatus.COMPLETED


def test_retry_respects_interval(db, lead_factory, campaign_factory):
    lead = lead_factory("busy")
    camp = campaign_factory([lead], retry_interval_minutes=240)
    run_tick(campaign_id=camp.id, ignore_window=True)
    cl = cl_for(db, camp.id, lead.id)
    assert cl.status == CampaignLeadStatus.RETRY_SCHEDULED
    # BUSY retries after half the interval, clamped into the calling window
    assert cl.next_attempt_at.replace(tzinfo=timezone.utc) >= utcnow() + timedelta(minutes=110)
    assert run_tick(campaign_id=camp.id, ignore_window=True)["queued"] == 0  # not due yet


def test_non_recoverable_failure_is_not_retried(db, lead_factory, campaign_factory):
    lead = lead_factory()
    camp = campaign_factory([lead])
    ids, _ = select_calls(db, campaign_id=camp.id, ignore_window=True)
    db.commit()
    lead_row = db.get(Lead, lead.id)
    lead_row.phone_number = "081234"  # corrupt -> INVALID_NUMBER at dial time
    db.commit()
    initiate_call(ids[0])
    call = calls_for(db, lead.id)[0]
    assert call.call_status == CallStatus.CANCELED and call.recoverable is False
    assert cl_for(db, camp.id, lead.id).status == CampaignLeadStatus.EXCLUDED


def test_callback_request_schedules_ai_recall_with_priority(db, lead_factory, campaign_factory):
    lead = lead_factory("callback_requested")
    camp = campaign_factory([lead])
    run_tick(campaign_id=camp.id, ignore_window=True)
    cl = cl_for(db, camp.id, lead.id)
    assert cl.status == CampaignLeadStatus.CALLBACK_SCHEDULED and cl.priority >= 10
    cb = db.scalar(select(Callback).where(Callback.lead_id == lead.id))
    assert cb.callback_type == CallbackType.AI_RECALL
    # the recall is placed once it is due, and marks the AI_RECALL callback completed
    run_tick(cl.next_attempt_at.replace(tzinfo=timezone.utc) + timedelta(minutes=1), campaign_id=camp.id,
             ignore_window=True)
    calls = calls_for(db, lead.id)
    assert len(calls) == 2 and calls[1].is_callback


# ----------------------------------------------------------------------------- DNC enforcement
def test_dnc_request_during_call_blocks_all_future_calls(client, auth, db, lead_factory, campaign_factory):
    lead = lead_factory("do_not_contact")
    other_camp_lead = lead_factory("interested")
    camp = campaign_factory([lead, other_camp_lead])
    run_tick(campaign_id=camp.id, ignore_window=True)
    db.expire_all()
    ld = db.get(Lead, lead.id)
    assert ld.do_not_contact and ld.contact_eligibility_status.value == "DO_NOT_CONTACT"
    assert cl_for(db, camp.id, lead.id).status == CampaignLeadStatus.EXCLUDED
    assert calls_for(db, lead.id)[0].call_outcome == CallOutcome.DO_NOT_CONTACT
    # no scheduler pass, retry, or manual call can reach the number again
    for i in range(3):
        run_tick(utcnow() + timedelta(days=i + 1), campaign_id=camp.id, ignore_window=True)
    assert len(calls_for(db, lead.id)) == 1
    h = auth()
    assert client.post("/api/v1/calls", headers=h, json={"lead_id": lead.id, "ignore_window": True}).status_code == 409
    call_id = calls_for(db, lead.id)[0].id
    assert client.post(f"/api/v1/calls/{call_id}/retry", headers=h).status_code == 409
    camp2 = client.post("/api/v1/campaigns", headers=h, json={"campaign_name": "Second"}).json()
    r = client.post(f"/api/v1/campaigns/{camp2['id']}/leads", headers=h, json={"lead_ids": [lead.id]}).json()
    assert r["assigned"] == 0 and r["skipped"][0]["reason"] == "do_not_contact"


# ----------------------------------------------------------------------------- simulation + analytics
def test_simulation_and_analytics_are_consistent(client, auth, db, lead_factory, campaign_factory):
    scenarios = ["highly_interested", "interested", "maybe_no_consent", "not_interested", "no_active_mortgage",
                 "no_answer", "busy", "voicemail", "do_not_contact", "wrong_person", "english_interested"]
    leads = [lead_factory(s) for s in scenarios]
    camp = campaign_factory(leads)
    res = run_simulation(camp.id, count=50, ignore_window=True)
    assert res["initiated"] >= len(scenarios) and res["completed"] == res["initiated"]

    h = auth(UserRole.VIEWER)
    ov = client.get("/api/v1/analytics/overview", headers=h).json()
    db.expire_all()
    calls = db.scalars(select(Call)).unique().all()
    assert ov["calls_total"] == len(calls) == res["initiated"]
    assert ov["hot"] == db.scalar(select(func.count(Lead.id)).where(Lead.lead_category == "HOT"))
    assert ov["warm"] >= 1 and ov["do_not_contact_leads"] == 1
    assert 0 < ov["connection_rate"] <= 1
    assert ov["estimated_cost_total_usd"] == round(sum(c.estimated_cost_usd or 0 for c in calls), 4)
    assert ov["consultation_bookings"] == 3  # highly_interested, interested, english_interested

    funnel = client.get("/api/v1/analytics/funnel", headers=h).json()
    counts = [s["count"] for s in funnel]
    assert counts == sorted(counts, reverse=True), funnel  # monotonic, nested stages
    assert funnel[-1]["count"] == 3

    daily = client.get("/api/v1/analytics/daily", params={"days": 7}, headers=h).json()
    assert len(daily) == 7 and daily[-1]["attempts"] == len(calls)
    outcomes = {o["outcome"]: o["count"] for o in client.get("/api/v1/analytics/outcomes", headers=h).json()}
    assert outcomes["DO_NOT_CONTACT"] == 1 and outcomes["QUALIFIED_LEAD"] == 3
    camps = client.get("/api/v1/analytics/campaigns", headers=h).json()
    assert camps[0]["attempts"] == len(calls)


def test_simulation_only_for_active_mock_campaigns(client, auth, lead_factory, campaign_factory):
    camp = campaign_factory([lead_factory()], start=False)
    r = client.post("/api/v1/demo/simulate", headers=auth(), json={"campaign_id": camp.id, "count": 1})
    assert r.status_code == 409


# ----------------------------------------------------------------------------- agent sandbox / settings
def test_agent_sandbox_and_prompt(client, auth):
    h = auth()
    r = client.post("/api/v1/agent/test-conversation", headers=h, json={
        "customer_turns": ["Yes, speaking.", "I don't have a mortgage."], "language_mode": "auto"})
    body = r.json()
    assert r.status_code == 200 and body["final_language"] == "en" and body["end_reason"] == "no_mortgage"
    assert body["extraction"]["mortgage_status"] == "NO_ACTIVE_MORTGAGE"
    p = client.get("/api/v1/agent/prompt", params={"language_mode": "id"}, headers=h).json()["prompt"]
    assert "OTP" in p and "AI" in p


def test_settings_view_has_no_secrets(client, auth):
    s = client.get("/api/v1/settings", headers=auth(UserRole.VIEWER)).json()
    text = str(s).lower()
    assert "test-mock-secret" not in text and "jwt" not in text and "api_key\":" not in text
    assert s["voice_provider"] == "mock" and s["real_calls_allowed"] is False
    assert {p["name"] for p in s["providers"]} == {"mock", "retell", "vapi", "bland"}


def test_scoring_rules_update_applies_to_new_calls(client, auth, lead_factory, db):
    h = auth()
    r = client.put("/api/v1/settings/scoring", headers=h, json={"hot_min": 90, "warm_min": 60})
    assert r.status_code == 200 and r.json()["hot_min"] == 90
    lead = lead_factory("maybe_no_consent")  # 50 pts: WARM by default, COLD with warm_min=60
    client.post("/api/v1/calls", headers=h, json={"lead_id": lead.id, "ignore_window": True})
    db.expire_all()
    assert db.get(Lead, lead.id).lead_category == LeadCategory.COLD
    assert client.put("/api/v1/settings/scoring", headers=h, json={"hot_min": 30, "warm_min": 60}).status_code == 422

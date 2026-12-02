# KPR Agent99 AI — Internal Build Contract

This is the single source of truth shared by the backend, voice/qualification, and frontend
workstreams. If you must deviate, keep the change backward compatible and note it in
`docs/CONTRACT_CHANGES.md`.

## 0. Repository layout

```
kpr-agent99-ai/
  backend/
    app/
      main.py                 # FastAPI app factory, CORS, routers, health
      core/                   # config.py (Settings), security.py, logging.py, deps.py
      db/                     # base.py, session.py
      models/                 # SQLAlchemy 2.0 models (one file per aggregate)
      schemas/                # Pydantic v2 API schemas
      api/v1/                 # routers: auth, users, leads, campaigns, calls, callbacks,
                              #          webhooks, analytics, settings, scheduler, demo
      services/               # business logic (leads, csv_io, eligibility, campaigns,
                              #   scheduler, calls, webhook_processor, analytics, consent)
      workers/                # celery_app.py, tasks.py
      voice/                  # [VOICE WORKSTREAM] provider interface + adapters + mock
      qualification/          # [VOICE WORKSTREAM] extraction, scoring, outcomes
      agent/                  # [VOICE WORKSTREAM] bilingual prompt + conversation engine
      seed.py                 # demo data seeding (python -m app.seed)
    alembic/ alembic.ini
    tests/                    # pytest (SQLite in-memory/file)
    requirements.txt requirements-dev.txt Dockerfile pytest.ini
  frontend/                   # Next.js (App Router) + TS + Tailwind + Recharts + Vitest
  docs/                       # ARCHITECTURE.md, IMPLEMENTATION_PLAN.md, PROVIDER_COMPARISON.md
  docker-compose.yml  .env.example  README.md
```

Ownership: **backend workstream** owns everything in `backend/` except `app/voice/`,
`app/qualification/`, `app/agent/` and their tests (`tests/voice/`, `tests/qualification/`,
`tests/agent/`), which the **voice workstream** owns. Frontend workstream owns `frontend/`.

## 1. Runtime facts

- Python 3.12, Node 24. No Docker/Postgres/Redis on the dev box: the backend MUST run with
  `DATABASE_URL=sqlite:///./kpr.db` and without Redis (`TASK_BACKEND=inprocess`).
  Postgres + Redis + Celery are used in docker-compose / production.
- Use portable SQLAlchemy types (`JSON`, `String` enums with `native_enum=False`), so models
  work on both SQLite and PostgreSQL. Alembic migrations must run on both.
- Backend on `http://localhost:8000`, API prefix `/api/v1`. Frontend on `http://localhost:3000`.
- Mock mode is default (`VOICE_PROVIDER=mock`). Real calls additionally require
  `ALLOW_REAL_CALLS=true`; otherwise real adapters raise `RealCallsDisabledError` on
  `create_outbound_call`.

## 2. Settings (`app/core/config.py`, pydantic-settings, env-driven)

```
APP_ENV=development|testing|production   APP_MODE=demo|live
DATABASE_URL=sqlite:///./kpr.db           REDIS_URL=redis://localhost:6379/0
TASK_BACKEND=inprocess|celery             ENABLE_INPROCESS_SCHEDULER=true
SCHEDULER_TICK_SECONDS=60
JWT_SECRET=change-me  JWT_EXPIRE_MINUTES=480
CORS_ORIGINS=http://localhost:3000
SEED_ADMIN_EMAIL=admin@kpr.local  SEED_ADMIN_PASSWORD=admin12345
VOICE_PROVIDER=mock|retell|vapi|bland     ALLOW_REAL_CALLS=false
PUBLIC_BASE_URL=http://localhost:8000      # used to build webhook URLs for providers
RETELL_API_KEY=  RETELL_AGENT_ID=  RETELL_FROM_NUMBER=  RETELL_WEBHOOK_SECRET=
VAPI_API_KEY=  VAPI_ASSISTANT_ID=  VAPI_PHONE_NUMBER_ID=  VAPI_WEBHOOK_SECRET=
BLAND_API_KEY=  BLAND_FROM_NUMBER=  BLAND_WEBHOOK_SECRET=
MOCK_WEBHOOK_SECRET=mock-secret
ANTHROPIC_API_KEY=  EXTRACTION_MODE=rules|llm|auto   EXTRACTION_MODEL=claude-sonnet-5-5
COMPANY_NAME=Agent99 Mortgage Advisory   AGENT_NAME=Sari
DAILY_CALL_LIMIT=100  MAX_RETRIES=2  RETRY_INTERVAL_MINUTES=120  MAX_CONCURRENT_CALLS=5
CALLING_TIMEZONE=Asia/Jakarta  CALLING_START_TIME=09:00  CALLING_END_TIME=17:00
DATA_RETENTION_DAYS=365  RECORDING_ENABLED=false
ESTIMATED_COST_PER_MINUTE_USD=0.12
```
`get_settings()` is `lru_cache`d. Voice modules receive settings via constructor args/the
factory, never import global state at module import time.

## 3. Enums (string values, shared everywhere, defined in `app/domain/enums.py`)

The **voice workstream** creates `app/domain/enums.py` FIRST (backend imports it):

- `MortgageStatus`: ACTIVE_MORTGAGE, NO_ACTIVE_MORTGAGE, MORTGAGE_PAID_OFF, UNCERTAIN, DECLINED_TO_ANSWER, UNKNOWN
- `CustomerInterest`: HIGHLY_INTERESTED, INTERESTED, MAYBE, NOT_INTERESTED, NEEDS_MORE_INFORMATION, UNKNOWN
- `InterestType`: FIXED, FLOATING, MIXED, UNKNOWN
- `LeadCategory`: HOT, WARM, COLD, UNSCORED
- `CallStatus`: QUEUED, INITIATED, RINGING, IN_PROGRESS, COMPLETED, NO_ANSWER, BUSY, FAILED, CANCELED
- `CallOutcome`: QUALIFIED_LEAD, INTERESTED, NOT_INTERESTED, NO_ACTIVE_MORTGAGE, CALLBACK_REQUESTED, DO_NOT_CONTACT, NO_ANSWER, BUSY, VOICEMAIL, FAILED, INCOMPLETE, WRONG_PERSON, PENDING
- `ContactEligibility`: ELIGIBLE, PENDING_CONSENT, DO_NOT_CONTACT, INVALID_NUMBER
- `CampaignStatus`: DRAFT, ACTIVE, PAUSED, STOPPED, COMPLETED
- `CampaignLeadStatus`: PENDING, QUEUED, IN_PROGRESS, RETRY_SCHEDULED, CALLBACK_SCHEDULED, DONE, EXCLUDED
- `LanguageMode`: auto, id, en
- `UserRole`: admin, supervisor, sales_agent, viewer
- `FollowUpStatus`: NEW, ASSIGNED, CONTACTED, CONSULTATION_SCHEDULED, CONSULTATION_DONE, CONVERTED, LOST
- `CallbackStatus`: SCHEDULED, COMPLETED, CANCELED, MISSED
- `CallbackType`: AI_RECALL, HUMAN_CONSULTATION
- `ConsentType`: TELEMARKETING_CALL, AI_CALL, FOLLOW_UP_CONTACT, RECORDING
- `ConsentStatus`: GRANTED, REVOKED, NONE
- `WebhookProcessingStatus`: RECEIVED, PROCESSED, DUPLICATE, IGNORED, FAILED
- `EventType`: call_initiated, call_ringing, call_answered, call_completed, call_failed, call_ended, transcript_available, recording_available

All are `class X(str, Enum)`.

## 4. Voice interface (voice workstream implements; backend consumes)

`app/voice/base.py`:
```python
class TranscriptTurn(BaseModel): role: Literal["agent","customer"]; text: str; timestamp_ms: int | None = None
class OutboundCallRequest(BaseModel):
    call_id: int; lead_id: int; campaign_id: int | None
    phone_number: str            # E.164, e.g. +6281234567890
    customer_name: str
    language_mode: LanguageMode  # campaign setting
    company_name: str; agent_name: str
    metadata: dict = {}          # backend passes {"mock_scenario": "..."} when lead has one
class OutboundCallResult(BaseModel): provider_call_id: str; status: CallStatus; raw: dict = {}
class CallDetails(BaseModel):
    provider_call_id: str; status: CallStatus; duration_seconds: int | None
    transcript: list[TranscriptTurn] | None; recording_url: str | None
    language_detected: str | None; started_at: datetime | None; ended_at: datetime | None
    end_reason: str | None; cost_usd: float | None
class NormalizedEvent(BaseModel):
    provider: str; event_id: str; event_type: EventType; provider_call_id: str
    occurred_at: datetime; status: CallStatus | None = None
    duration_seconds: int | None = None; transcript: list[TranscriptTurn] | None = None
    recording_url: str | None = None; language_detected: str | None = None
    end_reason: str | None = None   # no_answer|busy|customer_hangup|agent_hangup|voicemail|error
    failure_reason: str | None = None; recoverable: bool | None = None
    cost_usd: float | None = None; raw: dict = {}

class VoiceProviderError(Exception); class RealCallsDisabledError(VoiceProviderError)
class InvalidWebhookError(VoiceProviderError)

class VoiceProvider(ABC):   # all methods synchronous (httpx.Client)
    name: str; is_real: bool
    def create_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult
    def get_call_status(self, provider_call_id: str) -> CallStatus
    def get_call_details(self, provider_call_id: str) -> CallDetails
    def end_call(self, provider_call_id: str) -> None
    def validate_webhook_signature(self, body: bytes, headers: Mapping[str, str]) -> bool
    def handle_webhook(self, body: bytes, headers: Mapping[str, str]) -> list[NormalizedEvent]
        # validates signature (raise InvalidWebhookError) + parses into normalized events
    def get_transcript(self, provider_call_id: str) -> list[TranscriptTurn]
    def get_recording(self, provider_call_id: str) -> str | None
    def is_configured(self) -> bool
    implementation_status: Literal["full","adapter-only","mock"]
```
`app/voice/factory.py`: `get_voice_provider(name: str | None, settings) -> VoiceProvider` and
`list_provider_statuses(settings) -> list[dict(name, configured, implementation_status, is_real)]`.

`app/voice/mock.py` — `MockProvider(settings)`:
- `create_outbound_call` never touches the network. Picks a scenario from
  `req.metadata.get("mock_scenario")` or deterministically from a hash of the phone number.
- `simulate_call(provider_call_id) -> list[NormalizedEvent]` returns the full ordered event
  sequence (initiated → ringing → answered → completed/ended → transcript_available) for
  that call, including a realistic bilingual transcript for the scenario.
- `build_signed_webhook(event: NormalizedEvent) -> tuple[bytes, dict[str,str]]` producing an
  HTTP body + headers (`X-Mock-Signature: hex(hmac_sha256(MOCK_WEBHOOK_SECRET, body))`) so the
  real `/webhooks/mock` endpoint path can be exercised.
- Scenarios (`MOCK_SCENARIOS`): highly_interested, interested, maybe, not_interested,
  no_active_mortgage, paid_off, no_answer, busy, callback_requested, do_not_contact,
  english_interested, language_switch, wants_human, asks_guaranteed_savings,
  unknown_rate, incomplete, failed_recoverable, voicemail.

## 5. Qualification interface (voice workstream implements; backend consumes)

`app/qualification/schemas.py`: `ExtractionResult` (Pydantic) with fields:
customer_name, language ("id"|"en"|None), mortgage_status, mortgage_bank,
mortgage_duration_years (float|None), remaining_tenure_years, monthly_installment (int IDR|None),
outstanding_balance (int IDR|None), interest_rate (float % |None), interest_type,
customer_interest, interested_in_lower_installments (bool|None), interested_in_lower_interest,
follow_up_consent (bool|None), preferred_callback_time (datetime|None, Asia/Jakarta aware),
callback_requested (bool), wants_human (bool), do_not_contact (bool), call_outcome,
summary (str), confidence (0..1), field_confidence (dict[str,float]),
evidence (dict[str,str] — transcript quote per field), extraction_method ("rules"|"llm"),
extraction_errors (list[str]). Plus validators for ranges (installment 0..1e10, rate 0..30,
durations 0..40).

`app/qualification/extractor.py`:
`extract(transcript: list[TranscriptTurn], *, settings, reference_time: datetime, language_hint: str | None = None) -> ExtractionResult`
— rules-based bilingual extractor always available; LLM extractor (Anthropic) only when
`EXTRACTION_MODE in (llm, auto)` and key present; failures fall back to rules and record
`extraction_errors`. Never invents values: unknown → None.

`app/qualification/scoring.py`:
```python
class ScoringRules(BaseModel):  # defaults from spec; configurable
    active_mortgage: int = 30; mortgage_over_2_years: int = 10; has_remaining_tenure: int = 10
    lower_installments: int = 15; lower_interest: int = 15; refinancing_interest: int = 20
    consultation_agreed: int = 30; hot_min: int = 70; warm_min: int = 40
class ScoreResult(BaseModel): score: int; category: LeadCategory; breakdown: dict[str,int]
def score_lead(x: ExtractionResult, rules: ScoringRules = ScoringRules()) -> ScoreResult
```
`do_not_contact=True` → score still computed but backend always excludes from calling.

`app/qualification/outcome.py`: `determine_outcome(x: ExtractionResult, call_status: CallStatus, end_reason: str|None) -> CallOutcome`.

`app/agent/prompt.py`: `build_agent_prompt(company_name, agent_name, language_mode) -> str`
(full bilingual system prompt with stages 1–7, guardrails, scenario handling) and
`build_retell_llm_config(...)`, `build_vapi_assistant_config(...)` returning provider JSON.
`app/agent/engine.py`: deterministic `ConversationEngine` (state machine mirroring the prompt
policy) used for mock transcripts and the bilingual scenario tests.

## 6. REST API (backend implements; frontend consumes)

Auth: `Authorization: Bearer <jwt>`. Errors: `{"detail": "message"}` (FastAPI default).
Pages: `{"items": [...], "total": int, "page": int, "page_size": int}` with `page` (1-based),
`page_size` (default 20, max 100). Datetimes ISO-8601 with offset. Money = integer IDR.

Role permissions: admin = all; supervisor = all except user mgmt & settings writes & lead
delete; sales_agent = read leads/calls, update follow-up on leads assigned to them, callbacks;
viewer = read-only, masked phone everywhere.

### Auth / users
- `POST /auth/login` `{email, password}` → `{access_token, token_type:"bearer", user: User}`
- `GET /auth/me` → `User` = `{id, name, email, role, created_at}`
- `GET /users` → `User[]` (admin, supervisor) · `POST /users` `{name,email,password,role}` (admin) · `PATCH /users/{id}` (admin)
- `GET /users/agents` (any role) → `[{id, name, role}]` (active users only; for assignment dropdowns)

### Leads
`Lead` = `{id, full_name, phone_masked, phone_number|null (null for viewer), language_preference,
mortgage_status, mortgage_bank, mortgage_duration, remaining_tenure, outstanding_balance,
monthly_installment, interest_rate, interest_type, customer_interest, lead_score,
lead_category, follow_up_consent, preferred_callback_time, do_not_contact,
contact_eligibility_status, follow_up_status, assigned_agent_id, assigned_agent_name,
last_call_at, last_call_outcome, created_at, updated_at}`
- `GET /leads?q=&lead_category=&customer_interest=&mortgage_status=&contact_eligibility_status=&follow_up_status=&assigned_agent_id=&sort=-lead_score&page=&page_size=` → Page[Lead]
- `POST /leads` `{full_name, phone_number, language_preference?, consent_status?: "GRANTED"|"NONE", consent_source?, ...optional mortgage fields}` → Lead (409 duplicate phone)
- `GET /leads/{id}` → `Lead & {calls: Call[], qualifications: Qualification[], callbacks: Callback[], consents: Consent[], notes: Note[]}`
- `PATCH /leads/{id}` (any Lead editable field incl. follow_up_status, assigned_agent_id) → Lead
- `DELETE /leads/{id}` (admin) → 204
- `POST /leads/import` multipart `file` (CSV) → `{created, duplicates, invalid, errors:[{row, error}]}`
  CSV headers: `full_name,phone_number,language_preference,consent_status,consent_source,mortgage_bank,monthly_installment,notes` (only first two required)
- `GET /leads/export` (same filters) → `text/csv`
- `GET /leads/import-template` → `text/csv`
- `POST /leads/{id}/consent` `{consent_type, consent_status, consent_source}` → Consent
- `POST /leads/{id}/do-not-contact` `{reason}` → Lead
- `POST /leads/{id}/notes` `{text}` → Note `{id, author_name, text, created_at}`
- `GET /qualified-leads?lead_category=HOT|WARM&follow_up_status=&assigned_agent_id=&page=` → Page[Lead] (HOT+WARM, not DNC)

### Campaigns
`Campaign` = `{id, campaign_name, description, daily_call_limit, calling_start_time "HH:MM",
calling_end_time, calling_days [0-6 Mon=0], timezone, language_mode, provider, max_retries,
retry_interval_minutes, max_concurrent_calls, status, created_at, started_at,
stats: {assigned_leads, eligible_leads, attempts_today, remaining_today, answered_total,
qualified_total, completed_leads}}`
- `GET /campaigns` → Campaign[] · `POST /campaigns` → Campaign · `GET /campaigns/{id}` · `PATCH /campaigns/{id}`
- `POST /campaigns/{id}/start|pause|stop` → Campaign. Start → 409 if no ELIGIBLE assigned leads,
  or provider not configured, or provider real and ALLOW_REAL_CALLS=false.
- `POST /campaigns/{id}/leads` `{lead_ids?: int[], all_eligible?: bool}` → `{assigned, skipped:[{lead_id, reason}]}`
- `GET /campaigns/{id}/leads?status=&page=` → Page[`{lead: Lead, status, attempts, next_attempt_at, priority}`]

### Calls
`Call` = `{id, lead_id, lead_name, phone_masked, campaign_id, campaign_name, provider,
provider_call_id, call_status, call_outcome, language_detected, call_duration (seconds),
summary, attempt_number, estimated_cost_usd, has_recording, started_at, ended_at, created_at}`
- `GET /calls?campaign_id=&lead_id=&call_status=&call_outcome=&date_from=&date_to=&q=&page=` → Page[Call]
- `GET /calls/{id}` → `Call & {transcript: TranscriptTurn[] | null, extracted_data: object|null, confidence_score, recording_url|null}`
- `POST /calls` `{lead_id, campaign_id?}` → Call (manual call; eligibility + window enforced)
- `POST /calls/{id}/end` → Call · `POST /calls/{id}/retry` → Call (new call row)

### Callbacks
`Callback` = `{id, lead_id, lead_name, assigned_agent_id, assigned_agent_name, scheduled_at,
callback_type, callback_status, notes, created_at}`
- `GET /callbacks?callback_status=&callback_type=&assigned_agent_id=&lead_id=&page=` → Page[Callback]
- `POST /callbacks` `{lead_id, scheduled_at, callback_type, assigned_agent_id?, notes?}` · `PATCH /callbacks/{id}`

### Webhooks (no JWT; provider signature)
- `POST /webhooks/{provider}` → `{"status": "processed"|"duplicate"|"ignored"}`; 401 on bad signature.

### Analytics (all accept `campaign_id?`)
- `GET /analytics/overview` → `{total_leads, eligible_leads, calls_today, answered_today,
  unanswered_today, calls_total, answered_total, connection_rate, successful_conversation_rate,
  mortgage_identification_rate, interested_total, interested_rate, qualified_leads,
  qualified_rate, consultation_bookings, booking_rate, hot, warm, cold, conversion_rate,
  avg_call_duration, estimated_cost_total_usd, cost_per_successful_conversation_usd,
  cost_per_qualified_lead_usd, demo_mode: bool}`
- `GET /analytics/daily?days=14` → `[{date, attempts, answered, unanswered, interested, qualified, success_rate}]`
- `GET /analytics/interest-distribution` → `[{interest, count}]`
- `GET /analytics/funnel` → `[{stage, count}]` stages: Attempted, Connected, Conversation, Active mortgage, Interested, Qualified, Consultation booked
- `GET /analytics/outcomes` → `[{outcome, count}]` (terminal calls, most frequent first)
- `GET /analytics/campaigns` → `[{campaign_id, campaign_name, attempts, answered, qualified, conversion_rate, cost_usd}]`

### Settings / scheduler / demo / health
- `GET /settings` → `{app_mode, app_env, voice_provider, real_calls_allowed, recording_enabled,
  providers: [{name, configured, implementation_status, is_real}], company_name, agent_name,
  defaults: {daily_call_limit, max_retries, retry_interval_minutes, max_concurrent_calls,
  calling_timezone, calling_start_time, calling_end_time}, scoring_rules: ScoringRules,
  data_retention_days, supported_languages: ["id","en"]}` (never any secret values)
- `PUT /settings/scoring` (admin) `ScoringRules` · `PUT /settings/general` (admin) `{defaults?, data_retention_days?, company_name?, agent_name?}`
- `GET /scheduler/status` → `{mode, enabled, last_tick_at, active_campaigns, in_window_campaigns}`
- `POST /scheduler/tick` (admin/supervisor) → `{queued, initiated, skipped: {reason: count}}`
- `POST /demo/simulate` (admin, mock provider only) `{campaign_id, count?: int, ignore_window?: true}` → `{initiated, completed}` — runs calls through the mock provider end-to-end
- `GET /agent/prompt?language_mode=` (admin/supervisor) → `{language_mode, prompt}` (the system prompt sent to the provider)
- `POST /agent/test-conversation` (admin/supervisor) `{customer_turns: string[1..40], customer_name?, language_mode?}` →
  `{transcript, ended, end_reason, final_language, extraction, score}` (sandbox: engine + extractor + scoring, no phone call)
- `GET /health` → `{status:"ok"}` · `GET /health/ready` → `{status, database, redis|null, provider, real_calls_allowed}`

## 7. Changes made during implementation
- Campaign actions are three explicit routes (`/start`, `/pause`, `/stop`). An earlier catch-all
  `POST /campaigns/{id}/{action}` shadowed `POST /campaigns/{id}/leads` and was removed. Resuming a
  paused campaign is `POST /start`. Acting on a campaign in the wrong state → 409 with `detail`.
- Added `GET /users/agents`, `GET /analytics/outcomes`, `GET /agent/prompt`,
  `POST /agent/test-conversation` (documented in §6).
- `GET /health/ready` also reports `real_calls_allowed`.
- Production boot refuses a default/short `JWT_SECRET`, the default `MOCK_WEBHOOK_SECRET` and `*` CORS.
  Seeding in production refuses a weak `SEED_ADMIN_PASSWORD`. Demo role accounts (known passwords)
  are created only in `APP_MODE=demo` outside production.

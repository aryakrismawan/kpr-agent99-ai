# Architecture — KPR Agent99 AI

## 1. Overview

```
 CSV import / Lead API ──► leads (+ consent_records, do_not_contact)
                              │  eligibility engine (consent + DNC + valid +62 number)
                              ▼
 Campaign (window, daily limit, concurrency, retries, language, provider)
                              │
                 Scheduler tick (in-process thread or Celery beat, every 60 s)
                              │  selects ≤ remaining daily attempts, ≤ free concurrency slots
                              ▼
                 calls row (QUEUED) ──► task: initiate_call
                              │
                     VoiceProvider adapter  (mock | retell | vapi | bland)
                              │
                 AI voice agent on provider (bilingual prompt, app/agent/prompt.py)
                              │
 Provider ──► POST /api/v1/webhooks/{provider}  (signature → normalize → idempotent store)
                              │
                 webhook_processor: status state-machine (rank-ordered, out-of-order safe)
                              │  transcript_available
                              ▼
          qualification: extractor (rules | Claude LLM) → scoring → outcome
                              │
     lead updated · lead_qualifications row · callbacks (AI recall / human consult)
     DNC suppression · retry scheduling · consent records
                              ▼
               Analytics API ──► Next.js admin dashboard
```

## 2. Components

| Layer | Location | Notes |
|---|---|---|
| API | `backend/app/api/v1/*` | FastAPI, JWT auth, RBAC dependency `require_roles` |
| Domain services | `backend/app/services/*` | All business rules live here; routers are thin |
| Voice abstraction | `backend/app/voice/` | `VoiceProvider` ABC; factory chooses an adapter from `VOICE_PROVIDER` |
| Agent design | `backend/app/agent/` | `prompt.py` (provider prompt and config), `engine.py` (deterministic state machine used for mock calls and tests) |
| Qualification | `backend/app/qualification/` | `nlu.py` (bilingual parsing), `extractor.py`, `scoring.py`, `outcome.py` |
| Tasks | `backend/app/workers/` | `dispatch()` → Celery (`TASK_BACKEND=celery`), thread pool (`inprocess`), or inline (`sync`, tests) |
| DB | SQLAlchemy 2.0 + Alembic | Portable types: runs on PostgreSQL (prod) and SQLite (dev/test) |
| Frontend | `frontend/` | Next.js App Router, TypeScript, Tailwind v4, Recharts; talks only to `/api/v1` |

### Provider independence
Business logic never imports a concrete adapter. Every provider interaction goes through
`get_voice_provider()` and the normalized models (`OutboundCallRequest`, `NormalizedEvent`,
`CallDetails`). Each adapter maps its own status and end-reason vocabulary onto
`CallStatus` plus a normalized `end_reason` (`no_answer|busy|customer_hangup|agent_hangup|voicemail|error`).
To switch providers, change `VOICE_PROVIDER` (global default) or set `campaign.provider`.

## 3. Call lifecycle and state machine

`QUEUED → INITIATED → RINGING → IN_PROGRESS → {COMPLETED | NO_ANSWER | BUSY | FAILED | CANCELED}`

- Webhooks may arrive **duplicated or out of order**. Each event is first inserted into
  `webhook_events` with a unique key `(provider, event_id)`. If the insert hits the unique
  constraint, the event is a duplicate and is acknowledged without re-processing.
- Status changes only **move forward** by rank (`CALL_STATUS_RANK`). A late `ringing` event never
  overwrites `COMPLETED`.
- Transcript processing is separate from status: a transcript arriving before `call_ended` is
  stored and qualified, and the campaign-lead disposition runs once both are known.
- Qualification is idempotent per call: re-delivered transcripts do not create duplicate
  qualification rows unless the transcript content changed.

## 4. Scheduler

Per active campaign, on every tick:
1. Skip if outside the calling window (campaign timezone, `calling_days`, start/end time).
2. `remaining = daily_call_limit − attempts_today`. **Retries and callbacks count toward the
   limit.**
3. `slots = max_concurrent_calls − active_calls`.
4. Select up to `min(remaining, slots)` campaign leads with status
   `PENDING | RETRY_SCHEDULED | CALLBACK_SCHEDULED`, due now, ordered by priority, then due time.
5. Re-check eligibility **at dial time** (consent still granted, not DNC, no other active call
   for the lead). Ineligible leads become `EXCLUDED`.
6. Create a `calls` row, mark the campaign lead `IN_PROGRESS`, commit, then dispatch
   `initiate_call`.

Retry policy (`services/dispositions.py`):

| Outcome | Action |
|---|---|
| NO_ANSWER / VOICEMAIL | retry after `retry_interval_minutes` while attempts ≤ `max_retries` |
| BUSY | retry after half the interval |
| FAILED (recoverable) | retry; non-recoverable → DONE |
| CALLBACK_REQUESTED | `CALLBACK_SCHEDULED` at the customer's requested time (clamped into the window) |
| NOT_INTERESTED / NO_ACTIVE_MORTGAGE / QUALIFIED / INTERESTED | DONE (no retry) |
| DO_NOT_CONTACT | DNC list + consent revoked + excluded from **all** campaigns immediately |

## 5. Qualification

1. **Extraction**: the bilingual rules extractor is always available and deterministic. It finds
   the topic of each agent question, parses the customer's answer (money in juta/ribu/million,
   durations, rates, banks, fixed/floating, interest level, callback time), and scans for global
   intents (DNC, human request, callback). If `EXTRACTION_MODE=llm|auto` and a key is set, Claude
   (`EXTRACTION_MODEL`, default `claude-opus-5-5`) returns schema-constrained JSON. On failure it
   falls back to rules, and the error is recorded in `extraction_errors`.
2. **Never invent**: unknown values are `null`. Each field carries a confidence and an evidence
   quote from the transcript. Approximate answers ("sekitar", "kira-kira") lower field confidence.
3. **Scoring**: configurable `ScoringRules` (defaults from the brief). Score is capped at 100:
   HOT ≥ 70, WARM ≥ 40, otherwise COLD. NOT_INTERESTED is capped to COLD by default
   (`cap_not_interested_to_cold`), so a disinterested customer with an active mortgage never
   shows up as a qualified lead.
4. **Outcome**: `determine_outcome()` combines extraction, final call status, and end reason.

These scores are business prioritization rules, **not** credit or eligibility decisions.

## 6. Compliance controls

| Requirement | Control |
|---|---|
| Lawful basis / consent before contact | A lead is `ELIGIBLE` only with a GRANTED `TELEMARKETING_CALL` consent record (source required). CSV import does **not** grant consent unless the row includes `consent_status=GRANTED` plus a `consent_source`, and that is recorded with the importing user |
| Campaign activation | `start` returns 409 without eligible assigned leads, a configured provider, and (for real providers) `ALLOW_REAL_CALLS=true` |
| Opt-out | Detected in conversation (rules and LLM) or set manually → DNC table (by phone), lead flag, consents revoked, excluded from all campaigns, scheduled AI callbacks canceled |
| AI disclosure, company identification | Hard-coded in the agent's opening line and guardrails |
| Calling windows | Enforced by the scheduler and by manual call initiation |
| Data minimisation | Prompt forbids OTP/PIN/password/card data. Outstanding balance is asked only if the customer is comfortable |
| Access control | Roles: admin, supervisor, sales_agent, viewer. Phone numbers masked in listings and fully hidden for viewers |
| Secrets | Env only. `/settings` reports `configured: true/false`, never values |
| Webhook authenticity | Provider signature verification (HMAC, timestamp window), 401 on failure |
| Retention | `DATA_RETENTION_DAYS`: transcripts, recordings, and evidence older than the window are purged on the daily tick |
| Real-call safety | Mock is the default. Real adapters raise `RealCallsDisabledError` unless `ALLOW_REAL_CALLS=true` |

Items needing Legal/Compliance review: exact OJK telemarketing hours, the AI-disclosure wording,
consent wording and evidence standard, recording consent, retention period, and whether a DPIA
is needed under the PDP Law.

## 7. Deployment topology

```
                 HTTPS (reverse proxy / LB, TLS)
                 ├── dashboard.example.com ──► frontend  (Next.js standalone, :3000)
                 └── api.example.com ───────► backend   (uvicorn, :8000)  ◄── provider webhooks
                                                │  migrations + optional seed on start
                         postgres ◄─────────────┤
                         redis (broker) ◄───────┼──── worker (Celery: initiate_call, simulate_mock_call)
                                                └──── beat   (Celery beat: scheduler_tick every N s; ONE replica)
```

| File | Purpose |
|---|---|
| `docker-compose.yml` | Full stack, dev/demo defaults (mock provider, demo seed, ports on localhost) |
| `docker-compose.prod.yml` | Production overlay: `APP_ENV=production`, required secrets fail fast, no DB/Redis ports, `restart: always` |
| `docker-compose.test.yml` | Runs the backend (pytest) and frontend (vitest) suites in containers |
| `backend/Dockerfile` | `runtime` (API/worker/beat share one image) and `test` targets; non-root user; healthcheck |
| `frontend/Dockerfile` | `runtime` (standalone `node server.js`, non-root) and `test` targets; `NEXT_PUBLIC_API_URL` is a build arg |
| `backend/scripts/start-*.sh` | API (migrate → seed? → uvicorn), worker, beat, local dev |
| `deploy/redis/redis.conf` | Broker settings: `noeviction`, AOF persistence |

Task modes (`TASK_BACKEND`): `celery` in containers; `inprocess` (thread pool plus a scheduler
thread) for local development; `sync` in tests. The API forces a single uvicorn worker unless
`TASK_BACKEND=celery`, so the in-process scheduler never runs twice. Mock calls rebuild their
request from the database and feed signed events straight into the webhook processor, so they
work from any worker process without network access.

Logging goes to stdout in `timestamp level [logger] message` format. Phone numbers are masked
(`mask_phone`), and uvicorn access logs are off by default (`ACCESS_LOG=true` enables them)
because query strings can carry search terms such as phone numbers.

For local development without Docker: SQLite plus the in-process task runner and scheduler thread.

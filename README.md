# KPR Agent99 AI

AI outbound-calling platform for a **KPR Takeover** (mortgage refinancing) campaign in Indonesia.
A bilingual (Bahasa Indonesia / English) voice agent calls consented leads. It finds out whether
they have an active KPR, collects mortgage details (bank, remaining balance, monthly installment,
rate, tenor), gauges interest, and books a follow-up with a human consultant. Every lead is scored
**HOT / WARM / COLD**, and supervisors manage campaigns, calls and qualified leads from a web
dashboard.

> **Safe by default.** The app runs in **mock mode**: calls are simulated end to end, through the
> real signed-webhook, extraction and scoring pipeline, and no phone is ever dialed. Real dialing
> needs **both** `VOICE_PROVIDER=retell|vapi|bland` **and** `ALLOW_REAL_CALLS=true`. Leads are
> dialed only with documented consent, outside the DNC list, inside the calling window
> (Mon–Sat 09:00–17:00 WIB by default).

| | |
|---|---|
| Backend | FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (SQLite for dev and tests), Celery + Redis |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Recharts |
| Voice | Provider-agnostic interface: **Retell AI (primary)**, Vapi, Bland (skeleton), Mock |
| Extraction | Deterministic rules extractor; optional Claude (`claude-opus-5-5`) with rules fallback |

Docs: [Architecture](docs/ARCHITECTURE.md) · [Provider comparison](docs/PROVIDER_COMPARISON.md) ·
[API contract](docs/API_CONTRACT.md) · [Implementation plan](docs/IMPLEMENTATION_PLAN.md) ·
[Final report](docs/FINAL_REPORT.md) ·
[Free demo deploy: Cloudflare + Render (ID)](docs/DEPLOY_DEMO.md)

---

## 1. Quick start with Docker

Requires Docker with Compose v2.24+.

```bash
cp .env.example .env
docker compose up --build
```

| URL | |
|---|---|
| http://localhost:3000 | Dashboard |
| http://localhost:8000/docs | API docs (OpenAPI; disabled when `APP_ENV=production`) |
| http://localhost:8000/health/ready | Readiness: database, Redis, provider, real-calls flag |

The stack runs `postgres`, `redis`, `backend` (applies migrations and seeds demo data on start),
`worker` (Celery), `beat` (Celery beat, the scheduler tick) and `frontend`.

> These Docker files were written and checked statically (YAML structure, Postgres DDL generated
> offline, entrypoint scripts run locally, standalone frontend layout served). They have **not**
> been built on a machine with Docker yet. See [the final report](docs/FINAL_REPORT.md#7-known-limitations).

## 2. Local development without Docker

Requirements: Python 3.12, Node 20+ (tested with Node 24). Development uses SQLite and an
in-process task runner, so PostgreSQL and Redis are optional.

### Backend

```bash
cd backend
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env            # optional; the defaults are the same
alembic upgrade head            # create / migrate the database
python -m app.seed              # demo users, 64 leads, 2 campaigns, ~60 simulated calls
uvicorn app.main:app --reload --port 8000
```

`./scripts/start-dev.sh` runs the last three steps. Seeding is idempotent. `python -m app.seed --reset`
wipes and re-seeds (refused in production).

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
npm run dev                     # http://localhost:3000
```

### Demo accounts (created only in `APP_MODE=demo`, never in production)

| Role | Email | Password | Can |
|---|---|---|---|
| admin | admin@kpr.local | admin12345 | everything, including users, settings and the scoring rules |
| supervisor | supervisor@kpr.local | supervisor123 | campaigns, calls, leads, assignment |
| sales_agent | rani@kpr.local / dimas@kpr.local | sales12345 | qualified leads, follow-ups, notes, callbacks |
| viewer | viewer@kpr.local | viewer12345 | read only; phone numbers masked |

## 3. Using PostgreSQL and Redis locally (optional)

```bash
# PostgreSQL
DATABASE_URL=postgresql+psycopg://kpr:kpr_dev_password@localhost:5432/kpr
# Redis + Celery instead of the in-process runner
TASK_BACKEND=celery
REDIS_URL=redis://localhost:6379/0
```

With `TASK_BACKEND=celery`, also run `celery -A app.workers.celery_app worker -l info` and
**exactly one** `celery -A app.workers.celery_app beat -l info`. Or start only the infrastructure
with `docker compose up postgres redis` and run the Python processes on the host.

Migrations: `alembic upgrade head` (apply), `alembic revision --autogenerate -m "..."` (new
migration after a model change), `alembic downgrade -1` (roll back). The test suite checks that
the models and migrations stay in sync.

## 4. Mock mode

`VOICE_PROVIDER=mock` (the default) uses `MockProvider`:

- Each call is driven by the same deterministic conversation engine that mirrors the production
  agent prompt. It produces a realistic transcript and emits **HMAC-signed webhook events**
  (initiated → ringing → answered → ended → transcript). Those events go through the real webhook
  processor, so idempotency, out-of-order handling, extraction, scoring, retries and callbacks are
  all exercised.
- 21 scenarios: interested, highly interested, maybe, maybe without follow-up consent, not
  interested, no active mortgage, paid off, no answer, busy, voicemail, callback requested, do not
  contact, English speaker, language switch mid-call, wants a human, asks for guaranteed savings,
  unknown rate, incomplete, hung up midway, wrong person, recoverable failure. A lead's scenario comes from its `mock_scenario` field, or
  from a hash of its phone number.
- Mock mode never contacts a phone network. The mock provider has no HTTP client.

Ways to drive calls in mock mode:
- **Campaigns → (campaign) → Start**: the scheduler dials eligible leads inside the calling window,
  respecting the daily limit (100), concurrency (5) and retries (2).
- **Campaigns → (campaign) → Simulate calls**: runs N calls immediately and ignores the window.
- **Leads → (lead) → Simulate call (mock)**: one call for one lead.
- **Settings → AI agent sandbox**: type the customer's lines and see the agent's replies, the
  extracted data and the score. No call is created.

## 5. Configuring a real provider (Retell AI)

**Do not enable real calls without written authorization, consented leads and a test number you
are allowed to call.** Retell was chosen as primary for its documented Indonesian support, signed
webhooks and call-creation idempotency. Rationale and costs are in
[PROVIDER_COMPARISON.md](docs/PROVIDER_COMPARISON.md).

1. **Telephony.** Retell does not sell Indonesian numbers. Get an Indonesian caller ID from a
   carrier or SIP-trunk provider that terminates in Indonesia, then import it into Retell
   (*Phone numbers → Import via SIP trunk*). Foreign caller IDs connect poorly and may be filtered.
2. **Agent.** In Retell, create an agent (Retell LLM) with language **Indonesian / multilingual**.
   Paste the system prompt from **Settings → Provider system prompt** in the dashboard (or
   `GET /api/v1/agent/prompt`). It uses the dynamic variables `{{customer_name}}`, `{{company_name}}`,
   `{{agent_name}}` and `{{language_mode}}`, which the backend sends with every call.
3. **Webhook.** Set the agent's webhook URL to `{PUBLIC_BASE_URL}/api/v1/webhooks/retell` (public HTTPS).
   Retell signs webhooks with your API key, and the backend verifies the signature and rejects
   anything unsigned.
4. **Environment** (backend only; keys never reach the browser):
   ```bash
   VOICE_PROVIDER=retell
   RETELL_API_KEY=key_...
   RETELL_AGENT_ID=agent_...
   RETELL_FROM_NUMBER=+62...        # the imported number, E.164
   PUBLIC_BASE_URL=https://api.your-domain
   ALLOW_REAL_CALLS=false           # keep false until step 5
   ```
   Restart. **Settings → Voice providers** should show Retell as *configured*. While
   `ALLOW_REAL_CALLS=false`, any dial attempt is refused before an HTTP request is made.
5. **First authorized test call.** Create a lead for your **own, authorized test number** with
   consent recorded. Set `ALLOW_REAL_CALLS=true`, restart, and place one call from the lead page.
   Check the transcript, extracted data, the ID↔EN switch and the webhook flow before running a
   campaign. Until this has been done, the Retell integration counts as **untested**.

Vapi works the same way (`VOICE_PROVIDER=vapi`, `VAPI_API_KEY`, `VAPI_ASSISTANT_ID`,
`VAPI_PHONE_NUMBER_ID`, `VAPI_WEBHOOK_SECRET`; webhook `/api/v1/webhooks/vapi`). Bland is a
skeleton whose webhook signing is unverified.

Optional: `ANTHROPIC_API_KEY` turns on Claude-based post-call extraction (`EXTRACTION_MODE=auto`).
Values without transcript evidence are dropped, and any API error falls back to the rules
extractor.

## 6. Tests

```bash
# Backend: 147 tests (unit, API integration, bilingual scenarios 1-10 in ID and EN, provider adapters)
cd backend && python -m pytest

# Frontend: 19 tests (rendering, search, filters, CSV upload, campaign controls, call history,
# lead detail, responsive layout), typecheck, production build
cd frontend && npm test && npm run typecheck && npm run build

# In containers
docker compose -f docker-compose.test.yml run --rm backend-tests
docker compose -f docker-compose.test.yml run --rm frontend-tests
```

Tests use SQLite, the mock provider and `respx` HTTP mocks. They never touch the network or dial.

> **Windows:** run `npm test` from a shell whose current directory has an **uppercase** drive
> letter (`C:\...`). From a lowercase `c:\...` path, Vitest loads the suite twice and fails with
> "failed to find the runner".

## 7. Production deployment

```bash
cp .env.example .env    # then set the values below
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Required (compose and the app refuse to start without safe values): `POSTGRES_PASSWORD`,
`JWT_SECRET` (32+ random characters), `MOCK_WEBHOOK_SECRET`, `CORS_ORIGINS` (dashboard origin),
`PUBLIC_BASE_URL` (public HTTPS API URL), `NEXT_PUBLIC_API_URL` (inlined into the frontend at
build time). For the first start, set `SEED_ON_START=true` with a strong `SEED_ADMIN_PASSWORD` to
create the admin account. No demo users or data are created in production.

Put TLS and a reverse proxy in front of ports 3000 and 8000 (production binds them to
127.0.0.1). Run exactly one `beat`. Back up the `pgdata` volume.

Configuration per environment:

| | Development | Test | Production |
|---|---|---|---|
| Config | `backend/.env.example`, `frontend/.env.example` | `backend/tests/conftest.py`, `docker-compose.test.yml` | `.env.example` + `docker-compose.prod.yml` |
| Database | SQLite (or Postgres) | SQLite per test | PostgreSQL |
| Tasks | in-process thread pool | synchronous | Celery + Redis |
| Provider | mock | mock + respx | as configured; `ALLOW_REAL_CALLS` gates dialing |
| Data | demo seed | fixtures | none (admin only) |

## 8. Repository layout

```
backend/
  app/api/v1/         REST routes (auth, leads, campaigns, calls, callbacks, webhooks, analytics, system)
  app/services/       business logic: scheduler, call pipeline, compliance, analytics, demo
  app/voice/          VoiceProvider interface + mock / retell / vapi / bland adapters
  app/agent/          provider prompt + deterministic bilingual conversation engine
  app/qualification/  NLU, extractor (rules + Claude), scoring
  app/workers/        task dispatch (celery | inprocess | sync)
  alembic/            migrations
  scripts/            container + dev entrypoints
  tests/
frontend/src/
  app/                pages (overview, leads, campaigns, calls, qualified, settings, login)
  components/         UI kit, charts, call detail, forms
  lib/                API client, auth, hooks, formatting
deploy/redis/         Redis broker config
docs/                 architecture, provider comparison, contract, plan, final report
```

## 9. Compliance notes

Built-in controls: documented consent is required before dialing (and can be revoked at any
time); a DNC list is checked at scheduling time **and** at dial time; calls stay within the calling
window; the agent discloses that it is an AI at the start of every call; recording is off by
default; data retention is configurable; viewers see masked phone numbers; the agent never asks for
OTPs, PINs, passwords or banking credentials, and nothing of the kind is stored; the agent never
promises approval or guaranteed savings. Uploading a CSV of phone numbers does **not** make them
callable: rows import as *no consent* unless that row carries `consent_status=GRANTED` **and** a
`consent_source` (the evidence), and every import is audited. Consent wording, disclosure wording, calling hours
and retention **must be reviewed by Legal/Compliance** (UU PDP No. 27/2022, POJK 22/2023) before
any live campaign.

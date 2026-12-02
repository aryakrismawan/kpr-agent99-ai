# Final Implementation Report — KPR Agent99 AI

Date: 2026-12-02 · Status: **core platform implemented and tested in mock mode. Not yet run
against a live voice provider, Docker, PostgreSQL or Redis.**

## 1. Summary

The platform calls consented leads with a bilingual (ID/EN) AI agent, qualifies them for a KPR
takeover, scores them HOT/WARM/COLD, and hands qualified leads to human consultants through a web
dashboard. Everything runs in **mock mode** by default. Simulated calls travel the same path a
real call would: signed webhooks, idempotent processing, extraction, scoring, retries, callbacks,
analytics. No phone is dialed unless `VOICE_PROVIDER` is a real provider **and**
`ALLOW_REAL_CALLS=true`.

What has **not** happened yet, and what has to happen before any live campaign:
1. a real call through Retell (or Vapi) to an authorized test number;
2. building and running the Docker stack (no Docker on the build machine);
3. Legal/Compliance sign-off on the consent, disclosure, calling-hours and retention policies.

## 2. Features delivered

| Area | Delivered | Verified by |
|---|---|---|
| Voice abstraction | `VoiceProvider` interface; Mock, **Retell (primary)**, Vapi, Bland (skeleton) adapters; real-call guard enforced in the adapter before any HTTP request | 32 provider tests (respx-recorded shapes, signatures, status mapping, guard) |
| Bilingual agent | Provider system prompt (ID/EN/auto); deterministic conversation engine mirroring it; AI disclosure in the opening line; no rate/approval promises; never asks for OTP/PIN/password | 21 scenario tests: spec scenarios 1–10 in **both** languages, an EN→ID switch, AI honesty |
| Qualification | Rules NLU + extractor (bank, balance, installment, rate, tenor, interest, consent, callback time), optional Claude extraction (evidence required, rules fallback), configurable scoring (HOT ≥70, WARM 40–69, COLD <40) | NLU/extraction/scoring tests incl. fake-LLM and fallback |
| Leads | CRUD, search/filter, CSV import (validation, dedupe, per-row consent evidence) and export, notes, assignment, follow-up status | API tests |
| Compliance | Consent required to dial (rechecked at dial time), DNC list, calling window (Asia/Jakarta, Mon–Sat 09–17), retention job, masked phones for viewers, audit log, no credential collection | API + pipeline tests (consent revoked at dial time, DNC blocking, window) |
| Campaigns & scheduler | Draft/active/paused/stopped/completed; 100 attempts/day, 5 concurrent, 2 retries with interval; callbacks re-queued as AI recalls | Scheduler tests (daily limit, concurrency, window, retries, non-recoverable failures) |
| Calls & webhooks | Signed webhook verification, idempotency, out-of-order handling, status-regression guard, finalize waits for transcript | Webhook tests |
| Auth/RBAC | JWT login; admin / supervisor / sales_agent / viewer | RBAC matrix tests |
| Dashboard | Overview (KPIs, charts with table views), Leads + detail, Campaigns + detail, Call history + transcript modal, Qualified leads, Settings (providers, scoring, users, prompt, sandbox) | 19 Vitest tests, typecheck, production build, live smoke test |
| Deployment | Dockerfiles (runtime + test targets, non-root, healthchecks), compose for dev/prod/test, Redis config, start scripts, env templates | Static checks only (see §7) |

## 3. Verification performed

| Check | Result |
|---|---|
| Backend test suite (`pytest`) | **147 passed** (~70 s) |
| Frontend tests (`vitest`) | **19 passed** |
| Frontend typecheck / production build | pass / pass (11 routes) |
| Migrations ↔ models parity, upgrade + downgrade (SQLite) | pass (in test suite) |
| Postgres DDL (`alembic upgrade head --sql` against a Postgres URL) | generated cleanly (14 tables) — **not executed on a Postgres server** |
| Live smoke test: uvicorn + seeded DB + production frontend | 21 GET endpoints 200, CORS preflight from the dashboard origin OK, lead create → campaign assign → start → simulate → manual mock call completed as QUALIFIED_LEAD via webhooks, CSV template/export, scheduler tick (correctly skipped outside the window), pause/resume, 409 on an invalid transition, all 9 dashboard routes 200, security headers present, no errors in the server log |
| `start-api.sh` entrypoint on a fresh DB | migrate → seed → serve OK; forces 1 worker outside Celery mode |
| Frontend standalone runtime layout (as copied in the Dockerfile) | `node server.js` serves pages, CSS and JS |
| Celery app | tasks and beat schedule register — **not run against Redis** |

## 4. Provider decision

**Retell AI is primary, Vapi secondary, and Bland a skeleton.** Full research and sources:
[PROVIDER_COMPARISON.md](PROVIDER_COMPARISON.md).

- Retell documents Indonesian (`id-ID`), signs webhooks (timestamped, 5-minute replay window), and
  supports an `idempotency_key` on call creation, which prevents double-dialing when a worker
  retries. Its `disconnection_reason` values map cleanly onto the retry policy. There is no
  platform minimum.
- Vapi is equally capable, but webhook auth is configured per credential, delivery is
  single-attempt by default, and no call-creation idempotency was found. It is a ready fallback:
  `VOICE_PROVIDER=vapi`.
- Bland's webhook signing could not be verified, and its plan fee doubles the pilot cost.
- **No provider sells Indonesian numbers in a way that works for this out of the box.** An
  Indonesian caller ID from a carrier/SIP trunk is a separate procurement workstream.

## 5. Credentials and access needed for a live pilot

| Item | Used for | Where |
|---|---|---|
| `RETELL_API_KEY`, `RETELL_AGENT_ID` | create calls; webhook signature (signed with the API key) | backend env only |
| Indonesian caller ID imported into Retell via SIP trunk → `RETELL_FROM_NUMBER` | outbound caller ID | carrier contract + Retell console; needs business registration documents |
| Public HTTPS domain for the API → `PUBLIC_BASE_URL` | provider webhooks | DNS + TLS on the reverse proxy |
| Production secrets: `JWT_SECRET`, `POSTGRES_PASSWORD`, `MOCK_WEBHOOK_SECRET`, `SEED_ADMIN_PASSWORD` | app security; the app refuses to boot or seed with defaults | `.env` on the server / secret manager |
| `ANTHROPIC_API_KEY` (optional) | Claude post-call extraction | backend env only |
| Written authorization + an authorized test number | first live call | from the campaign owner |

API keys are read only from backend environment variables. They are never stored in the
database, returned by the API, or sent to the browser.

## 6. Estimated running cost (pilot)

Assumptions: 100 attempts/day × 22 days = 2,200 attempts/month, 45% connect, 2.5 billed min per
conversation, 0.2 min per unanswered attempt. Pricing is from secondary sources and must be
confirmed with the vendor.

| | Monthly |
|---|---|
| Retell platform (≈ $0.12/min: 2,475 conversation min + 242 unanswered min + numbers) | **≈ $330–350** |
| Vapi alternative | ≈ $310–330 |
| Bland alternative | ≈ $660 |
| Not included | Indonesian SIP termination per minute, number rental, hosting (a small VM or managed Postgres/Redis), optional Claude extraction (~990 transcripts/month; check current Anthropic pricing) |

At ~10% of conversations qualifying (~99 leads/month), platform cost is ≈ **$3.5 per qualified
lead**. The dashboard calculates the real cost per conversation and per qualified lead from actual
call data.

## 7. Known limitations

1. **Real provider integrations are untested live.** The Retell, Vapi and Bland adapters follow the
   providers' documentation and are tested against recorded request/response shapes, not real APIs.
2. **The live conversation is run by the provider's LLM, not our engine.** The 21 bilingual
   scenario tests exercise the deterministic engine that mirrors the prompt. The real agent's
   behavior (language switching, refusals, guardrails) must be validated on real calls.
3. **Retell has no documented end-call API.** With Retell, "End call" in the dashboard returns an
   error (409) saying so. The call carries on and is recorded normally when its webhooks arrive.
   Only the mock adapter can end calls today; Vapi live call control (`controlUrl`) is not implemented.
4. **ID↔EN switching mid-call on Retell is unverified** (multilingual agent setting plus prompt
   policy).
5. **Bland webhook signing is unverified.** The adapter uses our own shared-secret token in the
   URL.
6. **Docker, PostgreSQL, Redis and Celery were not run** (none installed on the build machine).
   The Postgres DDL and Celery registration were verified offline only. Scheduler limits have not
   been load-tested with concurrent workers on Postgres.
7. **The rules NLU is heuristic** (keyword and pattern based, tuned on ID/EN phrasings in the tests).
   Unusual phrasing can be misread; Claude extraction improves this but adds cost.
8. **The calling window is in WIB.** Leads in WITA/WIT zones get calls 1–2 hours later in their own
   local time.
9. **Analytics are aggregated in Python per request.** That's fine at pilot volume, but should move
   to SQL aggregation once call history grows to tens of thousands of rows.
10. **Auth is basic:** a JWT in browser localStorage with no refresh tokens, password reset, 2FA or
    login rate limiting.
11. **Compliance policy is not legal advice.** Consent/disclosure wording, calling hours, recording
    and retention need Legal/Compliance review against UU PDP 27/2022 and POJK 22/2023.

## 8. Recommended next steps

1. **Procure telephony:** an Indonesian caller ID via SIP trunk, imported into Retell.
2. **Deploy to staging** with the prod compose overlay, behind TLS. Run
   `docker compose -f docker-compose.test.yml run --rm backend-tests` there to confirm the images
   build and pass.
3. **First authorized live call** (README §5): verify webhooks, transcript, extraction, ID↔EN
   switching and the AI disclosure on a real call; then 10–20 calls to internal testers covering
   scenarios 1–10.
4. **Legal review** of the consent capture, AI disclosure, calling hours and retention; then set
   `REQUIRE_AI_CALL_CONSENT` and the window accordingly.
5. **Pilot:** 100 attempts/day on consented leads with daily human review of transcripts. Tune the
   prompt and scoring weights (Settings → Lead scoring) from the outcomes.
6. **Hardening:** login rate limiting, refresh tokens or httpOnly cookies, SQL-side analytics,
   per-lead time zones, error monitoring (e.g. Sentry), and Postgres backups.

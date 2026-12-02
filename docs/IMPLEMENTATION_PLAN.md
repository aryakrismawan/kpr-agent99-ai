# Implementation Plan

Repository state at start: README stub, `docs/API_CONTRACT.md` (build contract),
`backend/app/domain/enums.py`, backend `requirements*.txt`, and a prepared Python 3.12 venv.
No Docker, PostgreSQL, or Redis on the dev machine, so dev and test run on SQLite with the
in-process task backend. Docker Compose provides PostgreSQL + Redis + Celery.

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo inspection, provider research, ARCHITECTURE / PROVIDER_COMPARISON / this plan, `.gitignore` | done |
| 2 | Backend foundation: settings, DB session, models, Alembic migration, logging, Dockerfiles, compose, `.env.example` | done. Dockerfiles and compose are written but **not built or run** (no Docker on the dev machine). The Postgres DDL was generated offline with `alembic upgrade head --sql` |
| 3 | Core backend: auth + RBAC, leads (CRUD, CSV import/export, dedupe, consent, DNC, notes), campaigns, calls, callbacks, scheduler, task dispatch, webhook processor, analytics, settings | done, tested on SQLite. The Celery path is configured (task registration and beat schedule verified) but has not run against a live Redis |
| 4 | Voice: provider interface, mock provider (21 scenarios), Retell adapter (primary), Vapi + Bland adapters, bilingual prompt, conversation engine, extractor (rules + Claude), scoring, outcomes | done in mock mode. Retell/Vapi/Bland adapters are tested against **recorded request/response shapes** (respx), **not live APIs**. Claude extraction is tested with a fake client only |
| 5 | Dashboard: login, overview, leads (+detail), campaigns, calls, qualified leads, settings | done; production build OK; checked live against the real API |
| 6 | Tests: backend unit + API integration, bilingual conversation scenarios, provider mocks (respx), frontend (Vitest + Testing Library) | done: backend 147 passed, frontend 19 passed |
| 7 | End-to-end validation in mock mode, README, final report | done: live smoke test (uvicorn + seeded DB + production frontend build + CORS), entrypoint script run, standalone frontend layout served. See `FINAL_REPORT.md` |

Not done (blocked on external access or decisions): live provider calls (need credentials, an
Indonesian caller ID and an authorized test number), container builds, Postgres/Redis runtime
tests, and the legal review of consent and disclosure wording.

Key decisions (also in ARCHITECTURE.md):
- **Sync SQLAlchemy plus a thread-pool task runner** for dev, and Celery for prod. The same task
  functions are used by both, via `workers.dispatch`.
- **A deterministic conversation engine** mirrors the provider prompt policy. It generates
  realistic mock transcripts and makes bilingual behavior testable without network access.
- **Rules-first extraction** with optional Claude extraction (`EXTRACTION_MODE=auto` uses Claude
  when `ANTHROPIC_API_KEY` is set, and falls back to rules on any error).
- **Demo seed runs real pipeline code**: seeded calls go through the mock provider, signed
  webhooks, extraction, and scoring. Only their timestamps are spread across the past 14 days so
  the charts have history.
- **shadcn-style components written by hand**, not via the shadcn CLI (no interactive init), with
  Tailwind v4.

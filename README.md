# Placemark

**Your placement, in four deliberate steps.**

An approval-gated, multi-agent placement assistant for students. Upload a resume, search and rank
live job listings, draft a role-specific cover note and tailored resume, approve them explicitly,
and practise the interview. Nothing is ever submitted on the student's behalf.

[![CI](https://github.com/amaan-100/placemark/actions/workflows/deploy.yml/badge.svg)](https://github.com/amaan-100/placemark/actions/workflows/deploy.yml)
[Live demo](https://place-mark.vercel.app) ·
[Architecture](docs/architecture.md) ·
[Known gaps](docs/known-gaps.md) ·
[Product brief](PRODUCT.md)

![Placemark walkthrough: landing → profile → matches → draft → approval dialog → applied → practice → agent trace](docs/screenshots/demo.gif)

## The four steps

| Step | What happens |
| --- | --- |
| **01 Profile** | Upload a text-based PDF. The Resume Agent extracts skills and a short summary using PyMuPDF, a 116-term skill vocabulary with alias normalisation, and a grounded fact check. Skills that only appear as aspirations are ignored. |
| **02 Matches** | The Job Agent reads verified employer job boards (Greenhouse, Lever, Ashby, Amazon Jobs — 34 India-hiring companies in `backend/data/companies.json`), optional Adzuna/Jooble India when keyed, and remote feeds. It parses your role, level and location, hides senior/off-role/old/out-of-location roles with visible counts, scores resume **skill coverage** and reranks the top candidates with the LLM (failing open to the deterministic score). Cards show why a job fits and what's missing; sort by **Best fit**, **Newest**, **Pay** (disclosed INR) or **Nearest**. |
| **03 Approve** | The Document Agent writes a cover note and a tailored resume for one chosen role. Read both, edit them, then approve explicitly in the approval dialog. Editing an approved or applied draft resets it to `PENDING_APPROVAL`. |
| **04 Practice** | The Interview Agent asks role-specific questions one at a time (up to three turns) and scores each answer against a four-part rubric — relevance, structure, evidence, accuracy — keeping a history and weak areas. |

Throughout, an **Agent trace** drawer shows each agent step with its latency and whether AI or the
deterministic fallback produced it. Every draft, edit, approval, applied mark and deletion is also
recorded in `audit_events`.

## A closer look

| | |
| --- | --- |
| **Landing** — the promise is explicit: nothing is auto-submitted.<br>![Landing](docs/screenshots/landing.png) | **Profile** — resume facts, extracted skills and the search query in your own words.<br>![Profile](docs/screenshots/profile.png) |
| **Matches** — ranked listings with match scores, skills and deadlines.<br>![Matches](docs/screenshots/matches.png) | **Approve** — cover note and tailored resume side by side, with copy buttons.<br>![Approve](docs/screenshots/approve-draft.png) |
| **Approval dialog** — read carefully, tick the confirmation, then approve; edits reset approval.<br>![Approval dialog](docs/screenshots/approval-dialog.png) | **Applied** — `APPROVED → APPLIED` is the student's own record that they sent it, with a one-file download of both documents.<br>![Applied](docs/screenshots/applied.png) |
| **Practice** — one question at a time, scored against a visible rubric.<br>![Practice](docs/screenshots/practice.png) | **Agent trace** — every run recorded with latency, agent and AI/fallback state.<br>![Agent trace](docs/screenshots/trace.png) |

## What the agents do

| Agent | Responsibility |
| --- | --- |
| **Resume Agent** | Extracts text from the PDF, grounds skills against the document, and writes a short profile summary. |
| **Job Agent** | Fans out to employer boards and aggregators, normalises and dedupes listings, applies intent-aware level/location/freshness gates, scores resume skill coverage, reranks the top candidates against the resume, and returns an explainable, sortable ranking. If every live source is unreachable the request fails with a clear `503 jobs_unavailable` — no sample listings are ever shown. |
| **Document Agent** | Drafts the cover note and the role-targeted resume in one LLM call, then runs both through the grounding guards. |
| **Interview Agent** | Asks a role-specific question, evaluates the answer with a weighted rubric, and follows up on weak areas. |
| **Application Agent** | Enforces the approval gate and records the audit trail. It produces no text, so it appears in the approval queue and audit log rather than the trace drawer. |
| **Placement Orchestrator** | Wires the agents together and stores an `agent_runs` trace for every action. |

Calendar export (`export_ics`) and draft export (`export_drafts`) are recorded in the trace under
the `calendar` identity and the Document Agent respectively.

## Approval safety

The product's central promise: **no submission endpoint exists**.

- Drafts start at `PENDING_APPROVAL`. A student must explicitly approve (`POST /api/applications/{id}/approve`) before an application counts as ready.
- `APPLIED` is an explicit student action (`POST /api/applications/{id}/applied`, only from `APPROVED`, idempotent, audited as `application_marked_applied`) meaning "I sent this myself". Placemark never contacts an employer.
- Editing the cover note or resume draft on an `APPROVED` or `APPLIED` application resets it to `PENDING_APPROVAL`; a deadline-only edit keeps the status.
- Approved and applied drafts download as one `.txt` file holding the cover note and the resume draft (`GET /api/applications/{id}/export`).
- The approval dialog asks the student to confirm every claim matches their resume. The full record lives in `audit_events`.

## Grounding

Every AI-written resume draft passes two checks before it is shown:

1. **Pattern guard** (deterministic, always on) — numbers, named entities and skills must exist in
   the uploaded resume, and the job-relevant skills must survive the rewrite. A line that cannot be
   proven is dropped, never repaired. If the rewrite loses the required skills, the deterministic
   draft is used instead.
2. **Semantic audit** (LLM, when an LLM is configured) — the surviving draft is numbered and sent
   back with the original resume; lines the model judges unsupported are dropped and the rest are
   re-checked. The pass fails open to the pattern-approved draft when the model cannot answer.

The cover note is guarded by the pattern check. When the provider is unavailable, a deterministic
template writer produces a grounded draft from the same verified facts, and the trace records that
fallback mode ran.

## Architecture

```mermaid
flowchart TB
    subgraph client["Browser — React + TypeScript SPA"]
        UI["4-step workspace, approval dialog, trace drawer"]
    end

    subgraph server["FastAPI backend"]
        MW["Middleware: request IDs, session, rate limits"]
        RT["Routers: resume, jobs, applications, interviews, calendar, auth, dashboard"]
        OR["PlacementOrchestrator"]
        RA["Resume Agent"]
        JA["Job Agent"]
        DA["Document Agent"]
        IA["Interview Agent"]
        AA["Application Agent (approval gate)"]
        GR["Grounding guards: pattern + semantic audit"]
    end

    subgraph data["Data"]
        DB[("PostgreSQL (Neon) or SQLite: sessions, resumes, jobs, applications, interviews, agent_runs, audit_events")]
    end

    subgraph external["External services"]
        LLM["LLM provider: Ollama or OpenAI-compatible gateway"]
        JOBS["Employer job boards: Greenhouse, Lever, Ashby, Amazon Jobs · optional Adzuna/Jooble India · remote feeds"]
        AUTH["Neon Managed Better Auth (optional accounts)"]
        SENTRY["Sentry (optional error tracking)"]
    end

    UI -->|"REST /api · X-Session-Id · Bearer token"| MW
    MW --> RT
    RT --> OR
    OR --> RA
    OR --> JA
    OR --> DA
    OR --> IA
    OR --> AA
    DA --> GR
    RA --> LLM
    DA --> LLM
    IA --> LLM
    JA --> JOBS
    RT --> AUTH
    RT --> DB
    RT -.->|"unhandled errors"| SENTRY
```

*GitHub renders this as a diagram. A static PNG of the same diagram is kept at
[docs/screenshots/architecture.png](docs/screenshots/architecture.png), and a text version lives in
[docs/architecture.md](docs/architecture.md).*

Request flow:

1. `RequestContextMiddleware` assigns a request ID and emits structured logs.
2. `SessionMiddleware` resolves the workspace: a signed-in account's session, or the anonymous
   `X-Session-Id` / cookie session. On a first sign-in the browser's anonymous workspace is adopted.
3. `RateLimitMiddleware` applies per-session limits (API and upload buckets).
4. Routers call services and agents; every query is scoped by `session_id`.
5. Responses echo `X-Request-ID` and `X-Session-Id`; errors use a consistent JSON envelope with the
   request id.

More detail in [docs/architecture.md](docs/architecture.md).

## Stack

| Layer | Choices |
| --- | --- |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings, PyMuPDF, httpx |
| Data | Neon Postgres in production (psycopg), SQLite locally and in tests |
| AI | Ollama or any OpenAI-compatible gateway; deterministic fallback for every generation |
| Auth | Optional accounts with Neon Managed Better Auth (JWT/JWKS verification, server-side) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS v4, framer-motion, lucide-react |
| Tests & CI | pytest (177 tests), Vitest (19 tests), GitHub Actions running both plus typecheck/build |
| Ops | Render (backend), Vercel (frontend), optional Sentry, GitHub Actions deploy workflow |

## Quick start

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

- API docs: <http://127.0.0.1:8000/docs>. Alembic migrations run on startup
  (`alembic upgrade head` to run them manually).
- The app works with no LLM key: generation falls back to deterministic templates. To force that
  mode, set `LLM_PROVIDER=disabled`.
- Accounts, Sentry and a cloud LLM key are all optional; see [Configuration](#configuration).

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Production build: `npm run build` then `npm run preview`.

### 3. LLM providers (optional)

**Local Ollama**

```bash
ollama serve
ollama pull qwen2.5-coder:7b
```

Set `LLM_PROVIDER=ollama` in `backend/.env` and check `GET /api/llm/status`. The public response
only exposes `enabled` and `available`; provider, model, endpoint and model lists stay server-side.

**Cloud OpenAI-compatible gateway** (Groq is the default). Put the key only in `backend/.env`:

```dotenv
LLM_PROVIDER=openai_compatible
LLM_PROVIDER_LABEL=groq
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=<your-key>
LLM_MODEL=openai/gpt-oss-120b
LLM_JSON_MODE=true
LLM_REASONING_EFFORT=low
```

Groq's free tier is limited (10 requests/minute, 100 requests/day per model). `LLM_REASONING_EFFORT=low`
is required for the gpt-oss models — see the note in the provider table. A local per-process cap
(`LLM_DAILY_REQUEST_LIMIT`, default 90) applies as well.

**Other OpenAI-compatible providers.** Nothing is tied to Groq: point `LLM_BASE_URL` at any
OpenAI-compatible endpoint and set the key and model. Set `LLM_JSON_MODE=true` when the provider
supports `response_format` (the job rerank and document drafts ask for strict JSON).

| Provider | Base URL | Notes (Dec 2026) |
| --- | --- | --- |
| Groq | `https://api.groq.com/openai/v1` | Fast, strict JSON mode; free tier is tight (10 req/min, 100 req/day per model for `openai/gpt-oss-120b` / `gpt-oss-20b`). For gpt-oss models set `LLM_REASONING_EFFORT=low` — otherwise reasoning tokens can consume the reply budget and Groq returns `json_validate_failed` (the client retries once without JSON mode and a doubled budget, then falls back to templates). |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | Free tier with larger limits; pick a current Flash model. Free-tier prompts may be used to improve Google products — check before sending resumes. |
| Cerebras | `https://api.cerebras.ai/v1` | Very fast inference, free developer tier. |
| OpenRouter | `https://openrouter.ai/api/v1` | One key across many models (paid and some free). |
| Mistral | `https://api.mistral.ai/v1` | Free experiment tier, JSON mode. |
| DeepSeek | `https://api.deepseek.com/v1` | Low-cost paid API, reliable JSON. |

If the LLM is unavailable, slow, or returns unparseable output, every feature still works: job
rerank falls back to the deterministic fit score (`Template fit`), and documents/interviews use
their deterministic templates. Free tiers change often — check the provider's current limits and
data-use terms before relying on one.

## Testing and CI

```bash
# backend - isolated SQLite, fixture jobs, LLM_PROVIDER=disabled, no network needed
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

```bash
# frontend — Vitest, no browser needed (deadline maths, trace summaries, labels, steps)
cd frontend
npm test
```

The suite is **177 backend tests + 19 frontend tests**. GitHub Actions
(`.github/workflows/deploy.yml`) runs on every push and pull request: backend tests, frontend
typecheck + build, frontend tests. The `deploy` job `needs: test`, runs only on `main`, and only
after the test job passes.

## Configuration

Copy `backend/.env.example` to `backend/.env` and adjust. Key backend variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `DATABASE_URL` | `sqlite:///placement.db` | SQLAlchemy URL; Neon uses `postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `5`, `5` | Postgres connection pool |
| `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS` | `300`, `10` | Postgres connection lifecycle |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |
| `JOBS_PROVIDER` | `auto` | `auto` (employer boards + aggregators + remote feeds), `live` (Jobicy only), `multi` (same pipeline as auto) or `fixture` (deterministic test fixtures for tests/offline dev) |
| `JOBS_ATS_ENABLED`, `JOBS_AMAZON_ENABLED` | `true` | Public employer boards (Greenhouse, Lever, Ashby) and Amazon Jobs |
| `JOBS_REMOTE_ENABLED` | `true` | Jobicy + RemoteOK supplementary remote feeds |
| `JOBS_BOARD_CACHE_SECONDS`, `JOBS_BOARD_CONCURRENCY` | `900`, `8` | In-process board cache and parallel fetch limit |
| `JOBS_CANDIDATE_POOL` | `24` | Jobs kept per search so sort tabs stay instant |
| `JOBS_RERANK_ENABLED`, `JOBS_RERANK_LIMIT`, `JOBS_RERANK_TIMEOUT_SECONDS` | `true`, `20`, `25` | LLM rerank of the top gated candidates against the resume; fails open on timeout or error |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | empty | Free Adzuna India API key; off until both are set |
| `JOOBLE_API_KEY` | empty | Free Jooble India key (100 req/day); off until set |
| `JOBS_CACHE_TTL_SECONDS` | `3600` | Cached search TTL |
| `LLM_PROVIDER` | `auto` | `auto`, `ollama`, `openai_compatible` or `disabled` |
| `LLM_PROVIDER_LABEL` | empty | Display name, e.g. `groq` |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | OpenAI-compatible base URL |
| `LLM_API_KEY` | empty | Cloud provider key; backend only |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Cloud model ID |
| `LLM_JSON_MODE` | `true` | Send `response_format` when supported |
| `LLM_REASONING_EFFORT` | empty | `low` / `medium` / `high` for reasoning models; set `low` on Groq gpt-oss |
| `LLM_DAILY_REQUEST_LIMIT` | `90` | Local per-process cloud generation cap; `0` disables |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS` | `120`, `600` | Per-request timeout and token budget |
| `LLM_DOCUMENT_MAX_TOKENS` | `4000` | Budget for cover note + resume draft in one response |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://127.0.0.1:11434`, `qwen2.5-coder:7b` | Local Ollama |
| `MAX_UPLOAD_BYTES` | `8388608` | PDF upload limit (8 MB) |
| `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_UPLOAD_REQUESTS` | `120`, `12` | Requests per session per minute; upload bucket |
| `NEON_AUTH_BASE_URL`, `NEON_AUTH_JWKS_URL` | empty | Enable optional accounts (Neon Managed Better Auth) |
| `SENTRY_DSN` | empty | Enable optional Sentry error tracking for unhandled server errors |
| `SENTRY_TRACES_SAMPLE_RATE` | `0` | Sentry performance sampling (off by default) |

Frontend variables (Vite only exposes `VITE_`-prefixed values):

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_URL` | `http://127.0.0.1:8000/api` | Backend API base URL |
| `VITE_NEON_AUTH_URL` | empty | Neon Auth base URL; enables the sign-in / sign-up dialog |
| `VITE_SITE_URL` | `https://place-mark.vercel.app` | Absolute origin baked into the `og:` / `twitter:` tags |

## API overview

All routes are under `/api` unless noted. Every session-scoped route reads the `X-Session-Id`
header (or the session cookie), and a `Bearer` token when signed in.

- **Health & status:** `GET /api/health`, `GET /api/llm/status`, `GET /healthz`, `GET /readyz`
- **Sessions & auth:** `GET /api/session`, `DELETE /api/session`, `GET /api/auth/config`,
  `GET /api/auth/me`, `DELETE /api/auth/account`
- **Resume:** `POST /api/resume/upload`, `GET /api/resume/latest`, `DELETE /api/resume/current`
- **Jobs:** `POST /api/jobs/search`
- **Applications:** `POST /api/applications/draft`, `GET /api/applications`,
  `PATCH /api/applications/{id}`, `POST /api/applications/{id}/approve`,
  `POST /api/applications/{id}/applied`, `GET /api/applications/{id}/export`,
  `DELETE /api/applications/{id}`
- **Deadlines:** `GET /api/applications/{id}/deadline.ics`, `GET /api/reminders`
- **Interviews:** `POST /api/interviews`, `POST /api/interviews/{id}/evaluate`,
  `GET /api/interviews/{id}`, `GET /api/interviews`
- **Observability:** `GET /api/dashboard`, `GET /api/traces`

Errors use a consistent envelope:

```json
{
  "error": { "code": "job_not_found", "message": "Search for this job first." },
  "request_id": "..."
}
```

## Deploy: Vercel + Render + Neon

Intended for a non-commercial demo. Render's free web service sleeps after 15 minutes of
inactivity (the frontend shows a "waking the workspace" notice); Neon's free tier scales to zero
after 5 minutes; Vercel Hobby is for non-commercial projects.

1. **Neon Postgres** — create a project, copy the pooled connection string, and set it as
   `DATABASE_URL` in SQLAlchemy form with `?sslmode=require` (see the table above). Keep it only in
   Render's environment. Do not use Render's free Postgres, which expires after 30 days.
2. **Render backend** — create a Blueprint from the repo (`render.yaml` defines the free Python web
   service with root `backend`). Set the secrets `DATABASE_URL`, `CORS_ORIGINS` (the final Vercel
   origin) and `LLM_API_KEY`; optionally `SENTRY_DSN`. Verify `/healthz` and `/readyz`. Migrations
   run on startup. The free filesystem is ephemeral, so do not switch back to SQLite.
3. **Vercel frontend** — import the repo with Root Directory `frontend`, set
   `VITE_API_URL=https://<render-service>/api` (and optionally `VITE_NEON_AUTH_URL`,
   `VITE_SITE_URL`), and deploy. Add the final Vercel URL to Render's `CORS_ORIGINS` and redeploy.
   CORS allows every `*.vercel.app` origin via regex, so previews can call the backend too.

Deployment checks: open the Vercel URL after the service has been idle and confirm the wake notice
clears; upload a resume, search, draft, edit, approve, mark applied and download the export; confirm
the public API and traces never expose provider, model or endpoint details; confirm the app works
in deterministic fallback mode.

## Design notes

- **Brand mark** — "Placemark" (four corner brackets around one solid square) is defined once in
  `frontend/src/lib/mark.json`. `src/components/Brand.tsx` renders it in both headers, `public/favicon.svg`
  uses the same geometry, and `public/apple-touch-icon.png` (180×180) and `public/og.png` (1200×630)
  are generated from it with `npm run brand:assets` (Playwright).
- **Keyboard focus** — a 2px vermilion `:focus-visible` ring that lands on the first painted frame
  (`transition-colors` cannot fade it in); focus scrolls into view instantly; scroll-reveal blocks
  reveal immediately when focus enters them.
- **Tailwind source list** — `src/index.css` scans only `../index.html` and `./**/*.{ts,tsx}` with
  `@import "tailwindcss" source(none)`. Without that, Tailwind walks `dist/` and gate output and
  reads escaped class names back as classes to generate. Add any new class-bearing file to the
  `@source` list.
- **Accessibility** — semantic landmarks, skip link, focus trapping in dialogs, labelled controls,
  reduced-motion support, and a text-first palette with contrast-checked tones.

## Project layout

```text
placement-copilot/
├─ .github/workflows/deploy.yml   CI: pytest + vitest + typecheck + build → deploy on main
├─ backend/
│  ├─ app/
│  │  ├─ agents.py               Resume / Job / Document / Interview / Application agents
│  │  ├─ job_intent.py           query intent, gates, skill-coverage fit scoring, sort keys
│  │  ├─ job_rerank.py           LLM rerank of top candidates against the resume (fails open)
│  │  ├─ job_pay.py              INR stipend/CTC parsing for display and Pay sort
│  │  ├─ sources/                Greenhouse, Lever, Ashby, Amazon Jobs, Adzuna, Jooble, remote feeds
│  │  ├─ grounding.py            pattern guard + semantic-audit helpers
│  │  ├─ tools.py                skill vocabulary & aliases, PDF parsing, deterministic drafts, rubric
│  │  ├─ observability.py        optional Sentry wiring
│  │  ├─ middleware.py           session, rate limit, request IDs
│  │  ├─ routers/ · services/ · providers/
│  │  └─ models.py · schemas.py · config.py · main.py · errors.py · deps.py · db.py
│  ├─ migrations/                Alembic
│  ├─ data/                      companies.json (verified employer boards)
│  ├─ tests/                     177 pytest tests (API, job sourcing/fit/pay, grounding, skills, PDF, auth…)
│  │  └─ fixtures/jobs.json      deterministic listings, used only with JOBS_PROVIDER=fixture
│  └─ requirements.txt · requirements-dev.txt
├─ frontend/
│  ├─ src/
│  │  ├─ components/             Landing, Workspace, steps/, dialogs, Brand, ui
│  │  ├─ lib/                    auth, deadlines, roles, steps, agents, mark.json
│  │  ├─ api/                    client.ts, types.ts
│  │  ├─ utils/                  focus-scroll.ts, cn.ts
│  │  └─ **/*.test.ts            19 Vitest tests
│  ├─ public/                    favicon.svg, apple-touch-icon.png, og.png
│  ├─ scripts/brand-assets.mjs
│  └─ vercel.json · vite.config.ts
├─ docs/                         architecture.md, known-gaps.md, sources.md, job-sourcing-plan.md,
│                                plan.md, accounts.md, calendar-reminders.md, screenshots/
├─ render.yaml
├─ PRODUCT.md
└─ README.md
```

## Documentation

- [docs/architecture.md](docs/architecture.md) — request flow, data model, jobs pipeline
- [docs/sources.md](docs/sources.md) — job source register, terms, attribution and refresh rules
- [docs/job-sourcing-plan.md](docs/job-sourcing-plan.md) — legal sourcing plan; what shipped and what's next
- [docs/known-gaps.md](docs/known-gaps.md) — what is deliberately not built, and what's next
- [docs/plan.md](docs/plan.md) — production roadmap
- [docs/accounts.md](docs/accounts.md) — optional Neon Managed Better Auth setup
- [docs/calendar-reminders.md](docs/calendar-reminders.md) — deadline reminders and ICS export
- [PRODUCT.md](PRODUCT.md) — product brief, voice and constraints

## Honest limits

- No submission endpoint: Placemark prepares documents; the student sends them.
- Reminders live in the browser (`localStorage`) and calendar alarms come from the ICS export —
  no email is sent.
- The LLM has a deterministic fallback; traces show which mode ran without exposing provider
  details.
- Accounts are optional; anonymous workspaces are purged after 30 days of inactivity, and a
  signed-in account's workspace is never auto-deleted (the student can delete it at any time).
- Job search reads public employer boards and (when keyed) Adzuna/Jooble; it never
  scrapes LinkedIn or Naukri. Google for Jobs index lookups and a paste-a-job-link
  path that would cover those boards are the next phases in
  [docs/job-sourcing-plan.md](docs/job-sourcing-plan.md).
- Error tracking is optional and off unless `SENTRY_DSN` is set. See
  [docs/known-gaps.md](docs/known-gaps.md) for the full, honest inventory.

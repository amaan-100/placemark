# Architecture

```text
React/TypeScript SPA
  -> FastAPI routers and services
    -> session middleware (X-Session-Id + HttpOnly cookie)
    -> PlacementOrchestrator
      -> Resume | Job | Document | Interview | Application agents
        -> LLM provider (Ollama or OpenAI-compatible -> deterministic fallback)
        -> job sources (employer boards Greenhouse/Lever/Ashby/Amazon; optional Adzuna/Jooble; remote feeds)
        -> PyMuPDF resume parser
    -> SQLAlchemy + Alembic (SQLite now, Postgres later)
    -> agent_runs and audit_events
```

## Request flow

1. `RequestContextMiddleware` assigns a request ID and emits JSON logs.
2. `SessionMiddleware` resolves or creates an anonymous session.
3. `RateLimitMiddleware` applies per-session limits.
4. Routers call services and agents; every query is scoped by `session_id`.
5. The response includes `X-Request-ID` and `X-Session-Id`.

## Data model

- `sessions` — anonymous workspace identity.
- `resumes` — extracted text and skill facts, scoped to a session.
- `jobs` — normalized listings with source, description, posted date, level, salary and attribution, plus a per-search TTL.
- `applications` — drafts with `PENDING_APPROVAL` -> `APPROVED` -> `APPLIED` state.
- `interviews` — goal, current question/answer/score, `turn_count`, `max_turns`,
  and accumulated `weak_areas`.
- `interview_turns` — one row per answered turn (question, answer, score,
  feedback, rubric).
- `agent_runs` — observable trace for every agent action.
- `audit_events` — approval and draft audit trail.

## Jobs

Step 02 fans out to several sources in parallel (see
[`docs/sources.md`](sources.md) for the source register and terms):

1. **Public employer job boards** — Greenhouse, Lever, Ashby and Amazon Jobs
   for the companies in `backend/data/companies.json` (verified India-hiring
   boards). The board cache is warmed at startup.
2. **Licensed aggregators** — Adzuna India and Jooble India when their keys are
   set; off otherwise.
3. **Remote feeds** — Jobicy and RemoteOK as a supplementary pool.
4. **Test fixtures** — only via `JOBS_PROVIDER=fixture` in tests and offline
   development; production never falls back to sample listings.

If every live source is unreachable the search returns `503 jobs_unavailable`
with the standard error envelope. If at least one source answered and no listing
passed the gates, the response is an honest empty list with `sources_failed`
listing what was down. `sources_checked` reports which sources answered, and
each job records its origin so the UI can show it.

`backend/app/job_intent.py` turns the query and location into an intent and
applies explainable gates: freshness (45 days), level (an internship query
requires an intern role; senior/leadership roles are dropped for the student
default, an explicit "senior" query flips this), location (India city, other
India, remote worldwide; remote restricted to another region is hidden) and
role relevance (title > skills > description, with alias expansions). Each
candidate carries reasons and each hidden listing a reason count.

Fit is resume-centred: skills are read from the requirements/responsibilities
part of each listing and scored as **coverage** (matched / recognised job
skills, with a smoothed denominator for thin skill sets; 0–40 points), alongside
role relevance (0–30), level (0–15), location (0–8, a gate first and a small
tie-breaker second) and freshness (0–7). `backend/app/job_rerank.py` then asks
the configured LLM once per search to judge the top gated candidates against
the resume (fit 0–100, one-line reason, missing skills) and blends that 65/35
with the deterministic score; it fails open to the template score. Every job
exposes `fit_reason`, `fit_source` (`ai`/`template`), `matched_skills` and
`missing_skills`.

`backend/app/job_pay.py` parses disclosed INR pay from the salary field or the
description (`₹25,000/month`, `6–8 LPA`, `₹20L`) into a monthly number plus the
original label. INR pay can be sorted on; other currencies remain labels only.

Results are deduped (employer-direct copy wins), persisted as a 24-job
candidate pool so sort tabs stay instant, and returned in the requested order:
`fit` (default), `newest`, `pay` (disclosed INR first, undisclosed last) or
`near` (same city → remote → other India). Repeated searches are served from
the per-session cache until the TTL expires.

Still planned: Google for Jobs index lookups (to surface LinkedIn/Naukri
listings through their publisher links), a user-pasted job-link path and
job-alert email ingestion — see [`job-sourcing-plan.md`](job-sourcing-plan.md).

## LLM providers

`backend/app/providers/llm.py` supports Ollama's `/api/chat` endpoint and an
OpenAI-compatible `/chat/completions` endpoint, with strict timeouts and optional
JSON response formatting. Resume summaries, cover notes, interview questions, and
answer evaluations use the configured provider when it is available. Each call
records provider, model, latency, and fallback reason in the server-side trace;
public trace responses expose only AI-assisted versus deterministic fallback. The
Interview Agent asks follow-up questions targeted at the candidate's weak areas
and records a per-turn rubric (relevance, structure, evidence, accuracy). If
the provider is offline, slow, unauthorized, rate-limited, or returns invalid output,
the agents use their deterministic implementations so the approval flow still
works. Cover notes pass a guard that rejects unsupported experience claims such as
invented years, previous roles, metrics, or certifications. Local mode defaults to
`qwen2.5-coder:7b`; cloud mode uses `LLM_MODEL` and `LLM_API_KEY`. Set
`LLM_PROVIDER=disabled` to force fallback mode.

## Approval state

`DRAFT` -> `PENDING_APPROVAL` -> `APPROVED`.

The approval endpoint is a real state-changing action. Approval is idempotent and
recorded in `audit_events`. There is intentionally no automatic third-party
submission endpoint, matching the requirement that nothing is sent without
student approval.

## Errors and limits

- Consistent error envelope with `error.code`, `error.message`, and `request_id`.
- PDF magic-byte validation, page and size limits, and filename sanitization.
- Per-session fixed-window rate limits, stricter for resume uploads.
- Readiness endpoint checks the database before reporting ready.

## Next

- Add an OpenAI-compatible backend behind the same LLM interface.
- Extend the structured resume profile and add fact-to-source citations.
- Multi-turn interview state machine with weak-area memory (shipped).
- Docker Compose, Postgres, and CI.

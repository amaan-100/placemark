# Known Gaps and Future Plans

An honest inventory of what Placemark does not do yet, what we know is weak, and
what we would build next. Written deliberately rather than discovered by a judge:
knowing the boundaries of your own system is part of building it properly.

This file was added in a dedicated commit. It exists to record intent.

---

## Where we are

Shipped and verified on `main`:

- Resume parsing with grounded, validated skill extraction
- Live job search across verified employer job boards (Greenhouse, Lever,
  Ashby, Amazon Jobs), optional Adzuna/Jooble India, and remote feeds, with
  student-aware filtering, explainable ranking, hidden-result counts and an
  honest `503` when every source is down (no mock data in the product) — see
  2.6 and [sources.md](sources.md)
- Per-job cover note + role-targeted resume draft, grounded line by line by a
  pattern guard and an LLM semantic audit
- Server-enforced approval gate with a full audit trail
- `APPLIED` status: the student records that they sent the approved documents
- One-file download of the approved cover note and resume draft
- Deadline tracking with ICS calendar export (3-day and 1-day alarms)
- In-app deadline reminders with per-situation dismissal
- Mock interviews with a weighted rubric and weak-area tracking
- Accounts with cross-device sessions (Neon Managed Better Auth)
- Workspace and account deletion, 30-day anonymous retention
- **177 backend tests** and **19 frontend tests**, run in CI on every push,
  live on Render + Vercel + Neon
- Optional Sentry error tracking for unhandled server errors (`SENTRY_DSN`)
- A drawn brand mark — one SVG geometry behind the tab icon, both headers, the
  touch icon and the social preview card
- Keyboard focus that is always visible: every tab stop shows a vermilion ring
  at once, and the focused control is scrolled into view rather than fading in
  behind a smooth scroll

This document covers what is *not* in the list above.

---

## 1. Correctness and risk

### 1.1 CI runs the tests

**What:** `.github/workflows/deploy.yml` runs the backend test suite and the
frontend typecheck, build and unit tests on every push and pull request. The
`deploy` job `needs: test` and only runs on `main`, so a commit that breaks the
tests or does not compile no longer reaches production.

**Fix:** done. CI installs `backend/requirements-dev.txt`, runs
`python -m pytest -q`, installs the frontend with `npm ci` (with
`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` so it does not pull browsers), runs
`npm run build` (which includes `tsc --noEmit`) and `npm test` (Vitest).

**Frontend tests:** `frontend/src/**/*.test.ts` covers the pure modules —
deadline maths (`lib/deadlines.ts`), trace summaries, status and source labels,
posting ages and hidden-count summaries (`utils.ts`), agent labels and step
metadata (`lib/agents.ts`, `lib/steps.ts`): 19 tests, no DOM needed. Components and flows are still covered only by the
manual walkthrough. (The first run of these tests caught a real bug: the trace
summary checked the `llm` object instead of its `.used` flag, so the
"template fallback" label never appeared.)

### 1.2 Rate limiting is in-process only

**What:** `middleware.py` keeps request counts in a plain `defaultdict` +
`Lock`, with a hard `clear()` above 10 000 keys.

**Why it matters:** memory state resets on every restart and is not shared
between instances. It works because Render runs a single instance today.

**Fix:** move counters to Postgres or a managed key-value store, or accept the
current design and document it as single-instance-only.

**Risk of not doing it:** low today, high the moment the service scales. It fails
*silently* — limits simply stop being enforced across instances.

### 1.3 Anonymous work on a second device is lost on sign-in

**What:** an account owns exactly one workspace. If you browse anonymously on a
new device and then sign in there, you are switched to the account's workspace
and the anonymous drafts are orphaned.

**Why it matters:** it is silent data loss. No error, no warning.

**Done (the warning):** signing in from a browser that holds anonymous work now
stops at a confirmation step first: "Signing in switches workspaces". It says
the browser's resume, drafts and practice history stay behind if the account
already has a workspace, and offers **Stay signed out** or **Sign in and
switch**. Signing up is not warned about — a new account has no workspace, so
the server adopts the browser's anonymous one. The check is done in the
browser against the dashboard and latest resume; no backend change.

Also fixed alongside it: the soft "sign in to keep this" prompt after a resume
upload was wired to a stale `handleUpload` closure (missing state deps), so it
never actually opened; and the auth dialog's focus effect reset the typed
password whenever the parent re-rendered.

**Still open (the proper fix):** a merge on sign-in that re-parents `applications`
and `resumes`, re-creating job rows from stored company/title/url to sidestep the
`UNIQUE(session_id, source, external_id)` constraint.

### 1.4 Error tracking

**What:** the backend has optional Sentry error tracking. When `SENTRY_DSN` is
set, `init_error_tracking()` (called at startup) starts the SDK, and the
existing `unhandled_error_handler` reports each unhandled server error with the
request id, method and path as tags (`app/observability.py`). PII is off and
automatic framework integrations are disabled, so only what the handler
reports is sent. Without a DSN the whole module is a no-op.

**What remains:** a Sentry account and DSN still have to be created and set in
the Render dashboard (the variable is declared in `render.yaml`). Until then
runtime errors are only in the log stream, as before.

### 1.5 Neon backup and restore is untested

**What:** the project has snapshots and point-in-time restore available, but we
have never performed a restore.

**Why it matters:** a backup you have never restored is a hypothesis, not a
backup. The recovery path is also undocumented.

**Fix:** run one restore into a branch, confirm the data, and write down the
procedure.

---

## 2. Product depth

### 2.1 Skill extraction recall

The extractor is still precision-first, but its vocabulary is larger and common
spellings now meet on one word.

**Done:**

1. **Alias normalisation.** `nodejs`/`node js` → `node.js`, `k8s` →
   `kubernetes`, `js` → `javascript`, `ml` → `machine learning`, `reactjs` →
   `react`, `postgres` → `postgresql`, `golang` → `go`, `sklearn` →
   `scikit-learn`, `powerbi` → `power bi`, `csharp` → `c#`, `cpp` → `c++`,
   `dotnet` → `.net`, `rest api(s)` → `rest`, and more — 35 aliases in
   `SKILL_ALIASES`. The same map is used by the LLM grounding check, the
   tailored-resume job-skill match and the job-search tag lookup.
2. **Vocabulary expanded from 84 to 116 terms.** Go, Rust, Ruby, PHP, Kotlin,
   Swift, Scala, R, MATLAB, .NET, Spring Boot, Express, Flutter, React Native,
   Spark, Kafka, Hadoop, scikit-learn, NLP, deep learning, microservices, OOP,
   DSA, system design, DevOps, pytest, Jest, Selenium, Postman, Nginx, Firebase.
3. **Generic English words need a skill context.** `rest`, `sales`, `editing`,
   `security`, `communication`, `leadership` — and the new English-word skills
   like `go`, `rust`, `swift`, `spark`, `express`, `ruby` — only count on a
   skills-labelled line, inside a Skills section, or as a standalone
   comma-separated item. "the rest of my projects" no longer adds `rest`.
4. **Single-letter languages need a list context.** `C` and `R` are recognised as
   a list item or skills-line item only; `C++` and `C#` do not also report `C`.
5. **Near-duplicates collapse.** "Information Security" yields one skill, not both
   `information security` and `security`.
6. **Tests.** 14 new cases in `tests/test_skills.py` cover each change, including
   the `js`-inside-`next.js` trap and the original `java`/`JavaScript` and
   `go`/`Google` cases.

**Still weak:** a skill outside the vocabulary (or its aliases) is invisible to
the deterministic extractor; it has to come from the LLM pass and pass the
grounding check. Recall is larger, not complete.

### 2.2 `APPLIED` status

**What:** the status machine now runs `PENDING_APPROVAL → APPROVED → APPLIED`.
`APPLIED` is the student's own record that they sent the approved documents:
`POST /api/applications/{id}/applied` moves an approved application, writes an
`application_marked_applied` audit event, and refuses anything not yet approved.
The call is idempotent, and there is still no submission endpoint — the student
marks it themselves.

Editing the cover note or resume draft on an `APPLIED` application resets it to
`PENDING_APPROVAL`, the same rule as `APPROVED`; a deadline-only edit keeps the
status. The Approve step offers **Mark as applied** on an approved draft and an
**Applied** stamp once recorded, and the dashboard counts applied roles
separately from approved ones.

### 2.3 Export of approved drafts

**What:** an approved (or applied) draft now downloads as one plain-text file
holding both the cover note and the resume draft:
`GET /api/applications/{id}/export` returns `text/plain` with a
`Content-Disposition` filename such as
`placemark-nebius-application-integration-developer.txt`. The Approve step
offers **Download drafts** on the settled panel and a **Download** action on
each settled row of the approval queue; the export is recorded in the trace as
`Drafts exported`. A draft that has not been approved is refused (409).

Each document can still be copied to the clipboard one at a time, and nothing
is submitted anywhere.

### 2.4 The resume draft is re-targeted, with a pattern guard and a semantic pass

**What:** the Document Agent writes a genuinely role-targeted resume. It reorders
the sections and the entries inside them so the work that matches the posting
comes first, drops entries with nothing to do with the posting, rewrites the
summary around the skills the two documents share, and tightens the wording.

Every line goes through two grounding passes:

1. **Pattern guard (deterministic, always on).** Numbers, named entities, and
   skills have to exist in the uploaded resume, and the skills that make the
   candidate relevant to the job have to survive the rewrite. A line that cannot
   be proven is dropped, not repaired.
2. **Semantic audit (LLM, when an LLM is configured).** The surviving draft is
   numbered and sent back with the original resume. The model returns the
   numbers of lines the resume does not actually support; those lines are
   dropped and the rest re-checked through the same guard. If the model cannot
   answer, the pattern-approved draft is kept (the pass fails open); if the drop
   loses the job-relevant skills, the deterministic draft is used instead. The
   `semantic` block in the draft meta records `used`, `dropped` and any
   `fallback`.

The guard also drops a line rather than editing it, which means a good line can
be lost over one word it cannot place; when that happens the deterministic
summary takes its place so the draft still names the role.

**What is still weak:** the semantic pass audits the resume draft only. The
cover note is still guarded by the pattern check alone. And both passes are
judgements, not proofs — the honest claim is that the output is *checkable*
line by line, not that it is proven true.

### 2.5 PDF extraction robustness

**What:** a two-column resume (a sidebar and a main column) used to come out row
by row, interleaving the columns. `extract_pdf` now finds the gutter between two
text columns from PyMuPDF's word bounding boxes and reads each column top to
bottom, with full-width lines (the candidate's name, contact details) kept in
place. Single-column pages take the same code path as before.

**Tests:** `tests/test_pdf.py` builds three fixtures programmatically — a
two-column resume, a single-column resume and a two-column table — and checks
that columns are not interleaved, single-column order is unchanged, every table
cell survives, and the skills extract cleanly.

**What is still weak:** the column logic handles two columns, not three or more;
a three-column page falls back to PyMuPDF's flat text order.

### 2.6 Job finding: rebuilt around real, legal sources

**What was wrong:** Step 02 read Jobicy's latest 50 remote roles, ignored
`jobLevel`, `jobGeo`, `pubDate` and salary, and ranked by substring overlap.
"Cybersecurity internship" returned a CISO, senior engineers and a product
marketing director; nothing in India; nothing entry-level.

**What is there now (branch `feat/job-sourcing`):**

- 34 verified India-hiring employer boards via their public, documented APIs
  (Greenhouse, Lever, Ashby, Amazon Jobs) in `backend/data/companies.json`,
  with a startup board warmup and a 15-minute board cache.
- Optional Adzuna India and Jooble India connectors behind free API keys
  (`ADZUNA_APP_ID` / `ADZUNA_APP_KEY`, `JOOBLE_API_KEY`); attribution rules
  are in [sources.md](sources.md).
- A real intent + ranking pass (`backend/app/job_intent.py`): intern / entry /
  senior intent, level detection, India-city and remote-region eligibility,
  45-day freshness, role relevance with alias expansions, canonical resume-skill
  overlap, reasons on every kept job, and filter counts for hidden jobs.
- Dedupe by company + title + location with employer-direct copies winning.
- Job cards show a role-centred snippet, level, salary, relative posted age,
  source, attribution and a direct apply link.
- **Fit rework and sort tabs (follow-up commit):** skills are read from the
  requirements/responsibilities section of each listing and scored as coverage
  (matched ÷ recognised skills, smoothed for thin sets); weights are
  fit-first (role 30 + coverage 40 vs location 8 + freshness 7); the top 20
  gated candidates are reranked by the configured LLM against the resume
  (blended 65/35, fails open with a 25 s timeout); cards show
  `fit_source` (AI fit vs Template fit), matched coverage and missing skills;
  INR pay is parsed from the description; sort tabs offer Best fit, Newest,
  Pay (disclosed INR only) and Nearest. No fake "best company" score.
- No scraping of LinkedIn or Naukri; no login or anti-bot bypass anywhere.
- **No mock data:** the sample feed now lives only in `tests/fixtures/jobs.json`
  for pytest/offline dev (`JOBS_PROVIDER=fixture`); if every live source is
  unreachable the API returns `503 jobs_unavailable` (a partial outage with no
  matches returns an empty list plus `sources_failed`).

**What is explicitly not done yet (Phase 1–2 of
[job-sourcing-plan.md](job-sourcing-plan.md)):**

- **Google for Jobs index** via SerpAPI or JSearch (`gl=in`, city) — this is
  the clean path to LinkedIn, Naukri, Indeed and Shine listings; needs a paid
  key. Coverage would be "what Google indexes", not the boards' full inventory.
- **User-pasted job link / bookmarklet** — fetches one public page the student
  supplies, parses `JobPosting` JSON-LD, and drafts for it. Covers every board
  including Internshala and Unstop without scraping them.
- **Company signals** beyond name/type (ratings, size) if a licensed source
  ever supplies them — deliberately no invented "best company" score.
- **Saved searches + "new since your last visit"** and job-alert email
  ingestion; a scheduled refresh job instead of the in-process board cache.
- **Careerjet India** (publisher key, click-through links).
- **Registry growth** beyond the 34 verified boards (community additions).
- **Operator step:** create free Adzuna and Jooble accounts and set the keys in
  Render to switch those two sources on.

---

## 3. Polish

### 3.1 A preview deployment still advertises the production card

**What:** the social preview now ships — `public/og.png` (1200×630),
`public/apple-touch-icon.png` (180×180) and the matching `og:`/`twitter:` tags.
The absolute origin comes from `VITE_SITE_URL` (default
`https://place-mark.vercel.app`), so the tags follow the deployment rather than
being pasted into the HTML.

What remains: a Vercel **preview** deployment is not automatically given its own
`VITE_SITE_URL`, so it still points its preview card at the production origin.
That is correct for a card meant to show the product, but it is a deliberate
choice, not an accident — set `VITE_SITE_URL` on the preview if a
deployment-specific card is wanted.

**Why it matters:** small, and it is a silent failure in exactly the place a
judge is most likely to look — the link preview.

**Fix:** done, apart from the per-preview env var above. The PNGs are generated
by `npm run brand:assets` from the mark geometry in `frontend/src/lib/mark.json`,
so they are reproducible rather than mystery binaries.

### 3.2 Single JavaScript chunk

**What:** the build emits one JS bundle (~660 KB raw, ~200 KB gzipped) with no
code splitting or lazy loading.

**Why it matters:** fine on campus wifi, slow on a phone on mobile data, which is
exactly the target user's situation.

**Fix:** route-level `React.lazy` for the workspace, and check whether
`framer-motion` or `@neon/auth` can be deferred until they are actually needed.

### 3.3 Email verification is disabled

**What:** sign-up accepts any address, verified or not. Verification is off at the
Neon Auth level.

**Why it matters:** anyone can register with an address they do not own. Low risk
for a placement tool, but it is a real gap.

**Fix:** enable email verification using OTP — the shared Neon mailer supports
OTP but not verification links.

### 3.4 A deleted Tailwind rule kept coming back

**What:** Tailwind's automatic content detection scanned the whole project
folder, which includes `dist/` and the design gate's own `.taste-skill/` output.
Those hold built CSS containing escaped class names — `.focus\:outline-none:focus` —
which Tailwind read back as a class to generate. A rule deleted from the source
reappeared in the next build through the output that had quoted it.

**Why it matters:** it is a silent build-time lie. The source said one thing, the
stylesheet said another, and the stylesheet won. A rule that had been removed for
an accessibility reason (it suppressed the focus outline) was still shipping.

**Fix:** done. `frontend/src/index.css` now uses `@import "tailwindcss" source(none)`
with an explicit `@source` list — `../index.html` and `./**/*.{ts,tsx}` — so only
the app's own source is scanned. The 25 classes the stale scan had been inventing
were verified unused before the list was narrowed.

### 3.5 Keyboard focus could land on something invisible

**What:** three separate problems, all in the same area:

1. Tailwind's `transition-colors` also transitions `outline-color`, so a focused
   button faded its ring in from the button's own text colour — white on cream,
   invisible, for the length of the transition.
2. `focus:outline-none` on `<main>`, the step heading and the dialog panels
   removed the outline outright, with no `focus-visible` counterpart.
3. The page scrolls smoothly (`html { scroll-behavior: smooth }`), and the
   browser honours that when it brings a newly focused element into view. The
   scroll took about a second, and for that whole second the focused control was
   off-screen. Blocks that fade in on scroll were also still at opacity 0.

**Why it matters:** this is the app's main interaction and the whole product is a
form. A keyboard user who cannot see the focus is lost.

**Fix:** done. `* { outline-color: var(--color-accent) }` declares the colour up
front so the ring lands on the first painted frame; the unconditional
`outline-none` classes are gone, so the global `:focus-visible` ring applies to
everything; `frontend/src/utils/focus-scroll.ts` scrolls a focused control into
view instantly, leaving smooth scrolling for anchors; and `Reveal` reveals a
block immediately when focus enters it.

Verified in-browser: every tab stop shows a 2px vermilion ring at full opacity,
inside the viewport, on the first frame; a mouse-driven step change shows no
ring, a keyboard-driven one does.

---

## 4. Known limitations by design

These are deliberate choices, not oversights. Worth stating plainly.

### 4.1 Nothing is ever submitted to an employer

There is no submission endpoint in the codebase. Approval records the student's
decision and produces documents for them to send themselves.

This is the product's central promise. Auto-applying on someone's behalf, with an
AI-written resume and no human checking the final result, is not a favour to a
student.

### 4.2 Reminders are local, not emailed

Dismissal state lives in `localStorage`, and reminders are computed on request.
No email, no cron, no background jobs.

The ICS export covers the actual need better than email would: the alarms fire in
the student's own calendar, which they already trust, and work offline.

### 4.3 Anonymous sessions expire, accounts do not

Anonymous workspaces are purged after 30 days of inactivity. Account-owned
workspaces are never auto-deleted — signing in is an explicit request to keep
data, and the student has a delete button.

### 4.4 The LLM has a deterministic fallback

If the provider is unavailable, rate-limited, or returns unusable JSON, a
template writer produces a grounded draft from the same verified facts. The trace
records which mode ran.

This is deliberately not advertised in the interface. It is a safety net, not a
feature.

### 4.5 Model choice is adequate, not optimal

`google/gemma-4-31b-it` behind requesty.ai handles extraction and drafting well
once output is validated. Validation, not model size, is what makes the output
trustworthy — a larger model reduces hallucination rates but cannot guarantee
grounding.

### 4.6 No multi-tenant or team features

One account, one workspace. No sharing, no organisation accounts, no
collaboration. Out of scope for a student-facing tool.

---

## 5. Pitch deck vs. code

The deck (`PlaceMark — Pitch Deck.pdf`) is accurate on every core claim, but
two statements are now stale. Nothing here is a lie in the product; they are
places where the code moved ahead of the slide.

| Deck says | Code does |
| --- | --- |
| "Five agents, one orchestrator" | Correct — `PlacementOrchestrator` holds five agents: Resume, Job, Document, Interview, and Application. The Application Agent is the approval gate; it enforces the server-side approval requirement rather than producing text, so it shows up in the approval queue and the audit trail instead of the trace drawer. The trace shows the four that do the work, plus a "Calendar export" identity for the ICS export, which is not an agent. |
| "Email and calendar reminders" (listed as next) | Calendar reminders and ICS export ship today. Only email is still ahead. |
| "Drafts a job-specific cover note and tailored resume" | Correct — both documents are tailored to the posting now. The cover note is written for the role; the resume draft is reordered, trimmed, and re-summarised around the job's skills, under a line-level grounding guard. See 2.4. |

The deck also does not mention optional accounts or calendar export, both of
which are live. Its "Multi-turn interview" claim is correct — that shipped.

Two smaller notes: the deck writes the name "PlaceMark", the code and the
design system use "Placemark"; and the deck's cover reads "AgentX Hackathon ·
PS-06", which is the event name rather than the product name.

---

## Suggested order

Everything on the original list is done: CI with tests, the brand mark and
assets, the skill aliases and expanded vocabulary, the sign-in workspace
warning, the `APPLIED` status, the approved-draft export, the semantic resume
audit, optional Sentry error tracking, column-aware PDF extraction, and
frontend unit tests (see 1.1, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1).
Job finding was then rebuilt around real sources (2.6); its remaining phases
are listed in [job-sourcing-plan.md](job-sourcing-plan.md).

What is left is lower urgency or needs an operator: setting the free Adzuna
and Jooble keys, a Google for Jobs API key and the paste-a-link source (2.6),
connecting a Sentry account and setting `SENTRY_DSN`, the proper sign-in
workspace merge (1.3), shared rate limiting for more than one instance (1.2),
the restore rehearsal (1.5), and three-column PDF layouts (2.5).

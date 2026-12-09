# Known Gaps and Future Plans

An honest inventory of what Placemark does not do yet, what we know is weak, and
what we would build next. Written deliberately rather than discovered by a judge:
knowing the boundaries of your own system is part of building it properly.

This file was added in a dedicated commit. It exists to record intent.

---

## Where we are

Shipped and verified on `main`:

- Resume parsing with grounded, validated skill extraction
- Live job search (Jobicy + RemoteOK) with ranking and mock fallback
- Per-job cover note + role-targeted resume draft, grounded line by line
- Server-enforced approval gate with a full audit trail
- Deadline tracking with ICS calendar export (3-day and 1-day alarms)
- In-app deadline reminders with per-situation dismissal
- Mock interviews with a weighted rubric and weak-area tracking
- Accounts with cross-device sessions (Neon Managed Better Auth)
- Workspace and account deletion, 30-day anonymous retention
- **103 backend tests**, live on Render + Vercel + Neon
- A drawn brand mark — one SVG geometry behind the tab icon, both headers, the
  touch icon and the social preview card
- Keyboard focus that is always visible: every tab stop shows a vermilion ring
  at once, and the focused control is scrolled into view rather than fading in
  behind a smooth scroll

This document covers what is *not* in the list above.

---

## 1. Correctness and risk

### 1.1 CI runs no tests

**What:** `.github/workflows/deploy.yml` creates GitHub deployment records and
optionally triggers deploy hooks. It does not run `pytest` or `npm run build`.

**Why it matters:** a commit that breaks tests or fails to compile currently
reaches production unchallenged. The 103-test suite only protects us if something
runs it.

**Fix:** add a `test` job that installs dependencies, runs `pytest -q` and
`npm run build`, and gates the deploy job on it.

**Risk of not doing it:** highest on this list. It is the one gap that can turn a
small mistake into a broken demo.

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

**Fix (cheap):** a confirmation dialog explaining that signing in will switch
workspaces and the browser's drafts will not carry over. No backend change.

**Fix (proper):** a merge on sign-in that re-parents `applications` and `resumes`,
re-creating job rows from stored company/title/url to sidestep the
`UNIQUE(session_id, source, external_id)` constraint.

**Risk of not doing it:** low in a demo (needs a second device), but it is a real
correctness gap.

### 1.4 No error tracking

**What:** runtime errors are logged to Render's log stream and nowhere else.

**Why it matters:** a production failure is invisible unless a user reports it,
and Render's free tier has limited log retention.

**Fix:** Sentry (free tier) or an equivalent, wired into the FastAPI error
handlers that already exist.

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

The extractor is precision-first and deliberately conservative. Recall is
moderate. Current vocabulary is **84 terms**, matched with word boundaries, so it
never invents a skill — but it also misses things a real resume contains.

**1. Alias normalisation** *(biggest win for the least code)*

| Seen in resumes | Should match |
| --- | --- |
| `nodejs`, `node js` | `node.js` |
| `k8s` | `kubernetes` |
| `js` | `javascript` |
| `ml` | `machine learning` |
| `reactjs` | `react` |
| `postgres` | `postgresql` |
| `golang` | `go` |

**2. Vocabulary expansion.** Roughly 30 common terms are absent: Go, Rust, Ruby,
PHP, .NET, Spring Boot, Express, R, MATLAB, Spark, Kafka, Hadoop, scikit-learn,
NLP, Selenium, Jest, Postman, microservices, OOP, DSA, system design, and others.
A Go/Rust/infrastructure resume currently comes back thinner than it should.

**3. Guard generic English words.** The vocabulary includes `rest`, `sales`,
`editing`, `security`, `communication`, and `leadership`. Word boundaries do not
help when the skill *is* an ordinary word — "the **rest** of my projects" can add
`rest` as a skill. Fix by requiring a skills-line context or a comma-list.

**4. Single-letter languages.** `C` and `R` are rejected by the 2-character
minimum. Accept them only in list or skills-line context.

**5. Collapse near-duplicates.** A resume containing "information security"
yields both `information security` and `security`. Both strings are correct;
showing both is noisy.

**6. Tests.** `tests/test_skills.py` already covers the adversarial cases (the
`java`/`JavaScript` and `go`/`Google` traps). Each change above needs its own case.

### 2.2 No `APPLIED` status

**What:** approval records a decision, and the status machine ends at `APPROVED`.
Nothing tracks "I actually sent this one."

**Why it matters:** the brief asks the app to track applications. Today it tracks
*drafts and decisions*, which is honest but incomplete.

**Fix:** add `APPROVED → APPLIED` as an explicit student action, with an audit
entry. No submission endpoint — the student marks it themselves.

### 2.3 No export of approved drafts

**What:** documents can be copied to the clipboard one at a time.

**Why it matters:** applying to five roles means ten manual copies.

**Fix:** a download that bundles the approved cover note and resume draft.

### 2.4 The resume draft is re-targeted, but the guard is pattern-based

**What:** the Document Agent now writes a genuinely role-targeted resume. It
reorders the sections and the entries inside them so the work that matches the
posting comes first, drops entries with nothing to do with the posting, rewrites
the summary around the skills the two documents share, and tightens the wording.
Every line goes through a grounding guard first: numbers, named entities, and
skills have to exist in the uploaded resume, and the skills that make the
candidate relevant to the job have to survive the rewrite. A line that cannot be
proven is dropped rather than repaired, and if the rewrite loses the job-relevant
skills entirely the deterministic draft is used instead.

**What is still weak:** the guard is pattern-based, not semantic. It knows the
shapes of invented experience — invented years, percentages, employers,
certifications, "led a team" — and it checks every number, named entity, and
skill against the source. It does not understand meaning, so a rewritten line
that preserves every checked fact while changing what it says would pass. The
guard also drops a line rather than editing it, which means a good line can be
lost over one word it cannot place; when that happens the deterministic summary
takes its place so the draft still names the role.

**Why it matters:** the pitch deck says the Document Agent drafts "a
job-specific cover note and tailored resume". Both are tailored now. The honest
claim is that the output is *checkable* line by line, not that it is proven
true.

**Fix, for real:** a semantic check — an embedding or an LLM judge that compares
each generated claim against the source sentence it came from — replacing the
pattern list. The pattern guard stays as the cheap first pass.

### 2.5 PDF extraction robustness

**What:** PyMuPDF extracts a flat text stream. Multi-column and table-based
resumes — common in campus placement — can interleave text unpredictably.

**Why it matters:** garbled input means garbled skills, and the failure is not
visible to the user.

**Fix:** fixture tests with real multi-column and table PDFs, then
column-aware extraction if the tests show it is needed.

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

If work resumes on this project, the sequence that adds the most value per hour:

1. **CI tests** — protects everything else that follows
2. **Skill aliases + vocabulary** — direct improvement to a core feature
3. **Sign-in warning for the orphan case** — removes silent data loss
4. **OG image and icons** — cheap, visible
5. **APPLIED status** — completes the tracking story
6. **Semantic grounding check** — the pattern guard is the weak link in the
   tailored resume (see 2.4)
7. **Error tracking** — observability before any further growth

Everything beyond that is genuine but lower urgency.

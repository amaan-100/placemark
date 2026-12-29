# Job sourcing plan

> Status (29 Dec 2026): **Phase 0 implemented** on branch `feat/job-sourcing` —
> 34 verified employer boards (Greenhouse, Lever, Ashby, Amazon Jobs), Adzuna
> and Jooble India connectors behind free keys, intent-aware filtering,
> explainable ranking, dedupe, provenance fields and hidden-result counts.
> Phases 1–2 (Google for Jobs index, paste-a-link capture, saved-search alerts,
> Careerjet) remain. Implementation facts live in [sources.md](sources.md) and
> [known-gaps.md](known-gaps.md) §2.6. This is a product and sourcing plan, not
> legal advice — get counsel before commercialising. Terms and APIs change;
> re-read each source's terms before wiring it in.

## The problem with the current Job Agent

Today Step 02 talks to Jobicy only (`JOBS_PROVIDER=auto`), pulls its latest 50
remote listings, ignores `jobLevel`, `jobGeo`, `pubDate`, salary and description,
and ranks by substring overlap. A live probe on 29 Dec 2026:

| Query | What came back |
| --- | --- |
| `cybersecurity internship` | Sr. Security Engineer, Technical Product Marketing Director, Cybersecurity Engineer, CISO – Japan, Senior Infrastructure Security Engineer |
| `product intern` | Director of Product, CPTO, Senior Product Marketing Manager ×5 |
| `data analyst` | Data Engineer, Staff ML Infrastructure, Principal Clinical Data Scientist |

Zero internships, nothing in India, nothing entry-level. For a student in Mumbai
the results are useless — Jobicy is a small global-remote feed skewed to senior
US/EU roles. Meanwhile the roles students actually apply to are posted on
company career pages, Naukri, LinkedIn, Internshala and Adzuna/Jooble/Careerjet.

## What "good" looks like

For "cybersecurity internship · Mumbai / remote India":

- real intern / fresher roles at real companies (e.g. *CloudSEK — Customer
  Threat Advisor Intern, Bengaluru*, *PayPal — Cyber Security Engineer Intern,
  Bangalore*, *Amazon — Security Intern, Mumbai*), posted within the last 14 days;
- each card shows source, posted age, location, level and a direct apply link;
- an "Apply on Naukri / LinkedIn / company site" link always points to the
  original posting, so the student applies at the source;
- a saved search can tell them when something new matches;
- nothing is scraped in breach of a site's rules to make this work.

## Source landscape

Legend: **ATS** = employer career pages; **aggregator** = licensed third-party
API; **index** = reproduces Google for Jobs; **user-driven** = the student
supplies the page.

| Source | Access | India? | Entry-level? | Legal / terms basis | Priority |
| --- | --- | --- | --- | --- | --- |
| Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, Teamtailor, Personio (per-company public job-board JSON) | Keyless, documented, one request returns the whole open board | Yes — many India-hiring startups and scale-ups use these | Yes — internships show up here first, often before boards | Public endpoints built for careers pages. Lever's docs say published postings "may be scraped by third parties"; Greenhouse board API needs no key to read; Ashby's public job posting API is open. Link to the employer's apply page; don't repost as our own. | **P0** |
| Workday, Amazon Jobs, Y Combinator Work at a Startup, Eightfold / Phenom / Oracle Cloud (public career-site JSON) | Keyless per-tenant endpoints; Workday rate-limits hard (429 seen from one probe) | Yes — large India employers and big tech | Yes (Amazon internships, Workday interns) | Company career-site APIs; same rules: public data, gentle polling, link back. Treat as fragile, per-company connectors. | P1 |
| **Adzuna India** | Official REST API, free key, 19 country codes incl. `in` | Yes — adzuna.in claims 500k+ jobs, ~6,300 internship listings | Yes | Terms: free key for evaluation/personal/research and for public sites that show ads with an "Adzuna" label ≥116×23 linked to adzuna.in; snippet only, refresh live ads and remove closed; commercial licence needed behind login/paywall, for full descriptions or derived stats. Rate limits are in the account (reported ~2.5k–5k calls/month). | **P0** |
| **Jooble India** | Official REST API, key per country (`in.jooble.org`) | Yes | Yes | Free plan ~100 requests/day per key; snippet + link only; attribution "Jobs by Jooble". | **P1** |
| **Careerjet India** | Free publisher API (`search.api.careerjet.net/v4/query`, `locale_code=en_IN`, `contract_type=i`) | Yes | Yes (explicit internship contract type) | Publisher T&Cs: display to jobseekers and refer traffic via Careerjet links (revenue share); no bulk extraction, no competing database, no AI training, no analytics products. Must send `user_ip` / `user_agent` of the real end user. | P1 |
| **Google for Jobs via SerpAPI / JSearch / SearchApi** | Paid SERP API; `engine=google_jobs` (or `jsearch`), `gl=in`, city `location` | Yes | Yes | This is the legal way to *see* LinkedIn, Naukri, Indeed, Shine listings without touching those sites: Google indexes their `JobPosting` schema. No court has blessed SERP APIs (Google v. SerpApi was dismissed without prejudice in Dec 2026; terms give some vendor indemnity on paid plans). Results are a subset of what Google indexes; dedupe and link to the publisher via `via`/apply link. | **P1** |
| Dedicated Naukri / LinkedIn scraper APIs (SearchApi `naukri_jobs`, SerpAPI `linkedin_jobs`, API.SH, ReefAPI, Apify actors) | Paid third-party scrapers | Yes | Yes | Compliance sits with the vendor's scraping; our use is a paid API. Good optional provider; not the foundation. | P2 |
| **Naukri.com direct** | **No public API.** Terms bar automated extraction: "Extracting data from Naukri.com using any automated process such as spiders, crawlers etc. or through any manual process for a purpose which has not been authorised in writing" and "The Site uses technological means to exclude Robots etc. … You undertake not to circumvent these methods." robots.txt blocks ~12 AI crawlers site-wide; pages are reCAPTCHA-gated. | Yes (it is the India board) | Yes | Legal routes: (1) Google for Jobs index; (2) written permission / partner feed (their integrations are employer-side, commercial); (3) user-supplied link or job-alert email; (4) a licensed data vendor. Direct scraping is a contract breach risk, not a criminal one, unless anti-bot gates are bypassed (IT Act §43/§66). | P1 via Google index; P2 user link |
| **LinkedIn direct** | **No public read API.** The Job Posting API only posts jobs into LinkedIn and is closed to new partners; Job Library API is paid research-only; robots.txt restricts crawlers; User Agreement §8.2 bans bots/scraping. hiQ v. LinkedIn ended Dec 2022 with a $500k judgment and permanent injunction; hiQ agreed to respect the User Agreement. | Yes | Yes | Legal routes: (1) Google for Jobs index (LinkedIn listings carry an apply link); (2) **the original employer posting** — most LinkedIn jobs are syndicated from Greenhouse/Lever/Workday/Ashby, which we read directly; (3) user-pasted URL; (4) partner programs (Apply Connect / Job Posting) only if we become an ATS. Do not build a LinkedIn scraper. | P1 via Google index + ATS original; P2 user link |
| Internshala, Unstop | No public API; Internshala terms ban data mining | India-only, strong internships | Yes | User-pasted link (single public page); optional paid scraper API; ask for written permission. | P2 |
| Remote feeds: Himalayas, RemoteOK, Remotive, Jobicy | Keyless public APIs | Global remote | Few | Already partly used. Keep as a supplementary "remote" source, never the default. | Keep |

### Legality in one paragraph

India has no scraping statute. Exposure comes from four places: **contract**
(site terms are enforceable electronic contracts under the IT Act §10A; a
"no scraping" clause binds users), **copyright** (compilations such as job
boards' databases are protected — OLX won a permanent injunction against a
scraper that copied its listings in 2016), **the IT Act §43/§66** if you bypass
access controls (logins, CAPTCHA, IP blocks), and the **DPDP Act 2023** if you
collect personal data (a job ad is not personal data; a recruiter's email/phone
might be). The safe pattern is therefore: use licensed APIs and public
employer career-page endpoints; if a site's terms forbid automated collection,
don't collect it — reach its listings through the Google for Jobs index, a
licensed vendor, or the user's own browser.

## Rules of operation (all sources)

1. Keep `source`, `source_url`, `apply_url`, `attribution`, `posted_at`,
   `first_seen`, `last_seen` on every job. The card always shows where it came
   from and links to the original posting.
2. Read and log each source's terms (with date) before adding it; store the
   summary in `docs/sources.md`.
3. Honour robots.txt, publish a descriptive User-Agent with contact, rate-limit
   per host (ATS polling ≤ 2 req/s; honour Lever's `Crawl-delay: 1`), stop on
   403/429.
4. Never log in, never solve or bypass CAPTCHAs, never use residential proxies to
   evade blocks, never scrape a page whose terms forbid it.
5. Never store more than needed: snippets for Adzuna/Jooble, full text only
   where the source allows it; cache TTL per source; remove closed postings and
   refresh live ones (Adzuna requirement).
6. Honour attribution/display and link rules exactly (Adzuna label size and
   link; Jooble credit; Careerjet click-through links with the real `user_ip`
   and `user_agent`).
7. Don't build an independent mirror database from a source whose terms forbid
   it (Careerjet), and don't train models on that data.
8. If the site is ever monetised or gated: get commercial licences where the
   terms require one (Adzuna, Jooble, paid APIs).
9. Never auto-apply: the approval gate stays. Sending applications is a
   separate, later, user-approved integration.

## Architecture

```
                     ┌────────────────────────────┐
  query + location → │  Job search service        │
                     │  intent: role / level / loc │
                     └──────────────┬─────────────┘
                                    │ fan-out (parallel, cached)
     ┌──────────────┬───────────────┼────────────────┬─────────────────┐
     ▼              ▼               ▼                ▼                 ▼
 ATS registry   Adzuna India    Jooble India    Google Jobs index   Remote feeds
 (Greenhouse,   (key, 6h TTL)   (key, 12h TTL)  (SerpAPI/JSearch,   (Himalayas,
  Lever, Ashby,                                   gl=in, 6h TTL)      RemoteOK,
  SmartRec,                                                                 Jobicy)
  Amazon)                                                          + manual link
     │              │               │                │                 │
     └──────────────┴───────────────┴────────────────┴─────────────────┘
                                    ▼
              normalize → dedupe (company + title + location)
                        → pick apply link (employer-direct first)
                        → seniority / location / recency gates
                        → explainable fit score
                        → rank, page, show provenance + "why"
```

**Provider interface**

```python
class JobSource(Protocol):
    name: str
    attribution: Attribution | None      # label, url, min size
    can_store_description: bool
    ttl_seconds: int
    async def fetch(self, query: Intent) -> list[RawJob]: ...
```

`RawJob` carries the common fields; the normalizer maps them into the existing
`Job` model (extended with `description`, `posted_at`, `seniority`,
`employment_type`, `salary`, `apply_url`, `source`, `attribution`).

**ATS company registry** — `backend/data/companies.json`:

```json
{ "name": "CloudSEK", "ats": "greenhouse", "token": "cloudsek", "region": "in", "tags": ["security", "startup"] }
```

Seed with 100–200 verified India-hiring companies (Greenhouse/Lever/Ashby/SmartRecruiters
tokens confirmed by a probe script; a health check disables a board that 404s
for a week). Show the registry URL so companies can ask to be added/removed.
This is the single highest-value piece: internships appear on company career
pages first and in the cleanest legal shape.

**Freshness**

- ATS boards: polled by a scheduled job (GitHub Actions, every 3–6 h), stored
  as open/closed, pruned when the board no longer lists them. "New since your
  last visit" badge for saved searches.
- Aggregators: fetched on demand, cached per query (Adzuna 6 h, Jooble 12 h),
  never bulk-harvested.
- Every result shows `posted Xd ago`; results older than 30 days are hidden by
  default.

**Search UX**

- Query becomes intent: *role* + *seniority* (intern / new grad / junior /
  mid / senior) + *location* + *remote*; an intern query drops Director /
  Senior / Principal roles unless the title/level says intern/new grad.
- Location eligibility: Mumbai/Bengaluru/India, Remote (worldwide), Remote
  (India), Remote (region) — ineligible roles are hidden, not ranked low.
- Transparency line: *"Checked 412 listings from 5 sources → 9 entry-level
  matches in your location · 31 senior roles hidden · 2 sources unavailable"*
  with a "show all" toggle.
- Saved search → in-app "new matches" inbox (later email), not a loud blast.
- "Paste a job link" box: user pastes a LinkedIn/Naukri/Internshala URL; the
  backend fetches that single public page once, parses `JobPosting` JSON-LD
  (fallback: OpenGraph title/company/location), and lets the student draft for
  it. If the page refuses a server fetch, offer a bookmarklet that reads the
  page in the user's own browser and POSTs the parsed fields — the user's own
  session, no server-side scraping.

## Phased rollout

### Phase 0 — "real jobs, no keys" (1–2 sessions)

1. `JobSource` interface + RawJob normalizer + dedupe + provenance fields.
2. ATS connectors: Greenhouse, Lever, Ashby, SmartRecruiters, Amazon Jobs.
3. `companies.json` registry seeded with verified India/remote employers;
   probe script + health check.
4. New seniority/location/recency ranking (from the earlier redesign) on top.
5. Card UI: description snippet, posted age, level, location chip, salary,
   source + apply link, "why matched", "senior roles hidden" counter.

Exit test: "cybersecurity internship" in Mumbai returns real intern roles at
real companies with working apply links, and no directors.

### Phase 1 — "India boards, via their front doors" (2–3 sessions)

1. Adzuna India connector behind `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` (free key),
   with "Jobs by Adzuna" attribution and closed-listing refresh.
2. Jooble India connector behind `JOOBLE_API_KEY` (free, 100/day).
3. Google Jobs connector (SerpAPI or JSearch, `gl=in`, city location) behind a
   key — this is where LinkedIn/Naukri/Indeed listings enter, each with its
   publisher and apply link. Vendor chosen by price/sources; keep a fixture
   test per provider shape.
4. Scheduled refresh cron + saved-search "new since last visit".
5. Registry grows to 200+ companies (community PRs welcome).

### Phase 2 — "the student's own links and alerts"

1. "Paste a job link" ingest + bookmarklet fallback.
2. Careerjet India (publisher key) if its click-through model fits.
3. Email-alert ingestion: forward a Naukri/LinkedIn/Internshala alert email to
   a personal Placemark address; parse titles + links; adds them to matches.
4. Optional Internshala/Unstop via user links or a licensed scraper API.

### Phase 3 — "only if commercial"

- Written permission / partner feeds (Naukri, LinkedIn Apply Connect if we ever
  host applications, Internshala), commercial licences for Adzuna/Jooble,
  vendor indemnity review for the SERP API, legal review of the source list.

## Keys and cost (checked Dec 2026)

| Item | Cost | Needed for |
| --- | --- | --- |
| Greenhouse / Lever / Ashby / SmartRecruiters / Amazon Jobs | free, no key | Phase 0 |
| Adzuna developer key | free (limits in account; reported ~2.5k–5k/mo) | Phase 1 |
| Jooble India key | free, ~100 req/day | Phase 1 |
| SerpAPI Google Jobs / JSearch | free dev tier; paid from ~$25–75/mo | Phase 1 |
| Careerjet publisher key | free (revenue-share links) | Phase 2 |
| SearchApi Naukri/LinkedIn (optional) | paid, per search | Phase 2 |

## Tests and guardrails

- One fixture per connector (recorded JSON) + normalizer/dedupe tests.
- A `docs/sources.md` table with terms URL, date read, robots status,
  attribution rule, TTL, and refresh rule for each source.
- Registry probe test: every token in `companies.json` resolves (or is marked
  inactive), no network in CI — run as a separate weekly workflow.
- Compliance checks in review: attribution rendered, apply link is the original
  URL, no full-description storage where the source forbids it, TTL respected.

## Deliberate non-goals

- No LinkedIn or Naukri scrapers in v1 (no login, no CAPTCHA bypass, no proxy
  rotation).
- No auto-apply and no application submission; the approval gate remains.
- No collection of recruiter or candidate personal data.
- No mirror database of boards whose terms prohibit it.

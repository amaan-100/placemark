# Job source register

Every job source wired into Placemark, with the terms read on **29 Dec 2026**.
The product and legal reasoning behind these choices is in
[job-sourcing-plan.md](job-sourcing-plan.md). This is a working record, not
legal advice; re-read a source's terms before changing how its data is used.

## Rules every source must follow

1. Keep `source`, `url` (apply link), `attribution`, `posted_at` and
   `fetched_at` on every listing; the card links to the original posting.
2. Read and log the terms before adding a source; update this table.
3. Public, logged-out endpoints only. No login, no CAPTCHA bypass, no
   residential-proxy evasion. Honour robots.txt and rate limits.
4. Store only what the source allows. For Adzuna/Jooble that is the snippet;
   full descriptions are stored only for employer-board listings.
5. Remove closed listings: employer boards return only open postings; Adzuna
   requires closed jobs to be removed (cache TTLs do this).
6. Honour attribution and link requirements exactly (see the table).
7. Never present a posting as our own; never build an independent mirror
   database from a source whose terms forbid it.

## Sources

| Source | Endpoint | Key | Terms / notes | Attribution | Cache / refresh | Status |
| --- | --- | --- | --- | --- | --- | --- |
| **Greenhouse** (per company) | `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | none | Public Job Board API documented for careers pages; no key to read; requests may be rate limited. Link to the employer's apply URL. | none required — link to employer | in-process board cache 15 min; one retry on 429 | shipped |
| **Lever** (per company) | `GET https://api.lever.co/v0/postings/{token}?mode=json` | none | Documented Postings API; README says published postings "may be scraped by third parties". `api.eu.lever.co` for EU boards. | none required — link to employer | 15 min cache | shipped |
| **Ashby** (per company) | `GET https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true` | none | Public job posting API for careers pages; includes `employmentType`, `isRemote`, `publishedAt`, compensation summary. | none required — link to employer | 15 min cache | shipped |
| **Amazon Jobs** | `GET https://www.amazon.jobs/en/search.json?base_query=…&country=IND&result_limit=50&sort=recent` | none | Public careers search JSON used by amazon.jobs itself. Location arrives as `IN, MH, Mumbai` and is normalised to `Mumbai, India`. | none required — link to employer | per-query (one request) | shipped |
| **Company registry** | `backend/data/companies.json` | — | 34 boards verified on 29 Dec 2026 to list India-located or India-remote roles. A board that fails is skipped; a company can ask to be removed. | — | — | shipped |
| **Adzuna (India)** | `GET https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=…&app_key=…&what=…&where=…&max_days_old=30` | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` (free) | Developer terms: free key for personal/research and for public sites that show listings with the Adzuna label; snippet only; refresh live ads and remove closed ones; commercial licence if behind a login/paywall, for full descriptions, or for derived stats. | label "Adzuna" ≥116×23 linked to adzuna.in; the card shows "Jobs by Adzuna" | per-search cache (1 h search TTL) | shipped, off until keyed |
| **Jooble (India)** | `POST https://in.jooble.org/api/{key}` | `JOOBLE_API_KEY` (free, 100 req/day) | REST API for webmasters; country-specific key; snippet + link only; free plan ~100 requests/day. | "Jobs by Jooble" | per-search cache | shipped, off until keyed |
| **Jobicy** | `GET https://jobicy.com/api/jobs?count=100` | none | Public remote-jobs API; unified endpoint returns `jobDescription`, `jobLevel`, `jobGeo`, `pubDate`, salary. Kept as a supplementary remote feed (US/EU-skewed, senior-heavy — now filtered). | "Jobicy" | per search | shipped |
| **RemoteOK** | `GET https://remoteok.com/api` | none | Public JSON feed; remote only; `date`, tags, salary. | "RemoteOK" | per search | shipped |
| **Test fixtures** (tests only) | `backend/tests/fixtures/jobs.json` | — | Deterministic listings for pytest and offline dev; selected with `JOBS_PROVIDER=fixture`. Production (`auto`) never falls back to them — an all-sources outage is a `503 jobs_unavailable`. | "Test fixtures" | immediate | shipped |

## Wired architecture notes

- **Intent + gates:** `backend/app/job_intent.py` parses role, seniority and
  location; drops senior/leadership roles (or allows them for an explicit
  "senior" query), roles older than 45 days, roles outside the candidate's
  location (including remote roles restricted to other regions), and off-role
  listings. Hidden counts are returned to the UI.
- **Dedupe:** by normalised company + title + location; employer-direct
  (Greenhouse/Lever/Ashby/Amazon) wins over aggregators and remote feeds.
- **Scoring:** role match (title > skills > description), canonical resume-skill
  overlap, level fit, location fit, freshness. The top candidates are reranked
  with skill extraction (truncated description) so the hot path stays fast.
- **Board warmup:** on startup the API warms the board cache in the background;
  the first search then costs only ranking + aggregator calls.
- **Caching:** search results per session/query/location for `JOBS_CACHE_TTL_SECONDS`;
  employer boards in-process for `JOBS_BOARD_CACHE_SECONDS`.

## Not yet wired (see job-sourcing-plan.md)

| Source | Why it is next | Requirement |
| --- | --- | --- |
| Google for Jobs via SerpAPI / JSearch (`gl=in`) | Surfaces LinkedIn, Naukri, Indeed and Shine listings legally, with each publisher's apply link | paid API key |
| User-pasted job link / bookmarklet | Covers every board, user-initiated only | small feature |
| Careerjet India | Free publisher API with an internship contract type | publisher key + real `user_ip`/`user_agent` |
| Job-alert email ingestion | Naukri/LinkedIn/Internshala alerts become matches | product work |

## India legal context (read before expanding collection)

India has no scraping statute. Exposure comes from contract (site terms are
enforceable electronic contracts under the IT Act §10A), copyright in
compilations (OLX obtained a permanent injunction against a scraper copying
its listings, Delhi HC 2016), IT Act §43/§66 when access controls are bypassed,
and the DPDP Act 2023 for personal data. Job ads are generally not personal
data; recruiter contact details can be. Nothing here is legal advice.

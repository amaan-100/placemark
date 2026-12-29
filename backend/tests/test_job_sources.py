from datetime import datetime, timedelta, timezone

from app.job_intent import parse_intent, rank_with_report
from app.sources import collect_jobs, load_registry
from app.sources.aggregators import (
    fetch_fixture,
    normalize_adzuna,
    normalize_jobicy,
    normalize_jooble,
    normalize_remoteok,
)
from app.sources.ats import (
    CompanyBoard,
    clear_board_cache,
    normalize_amazon,
    normalize_ashby,
    normalize_greenhouse,
    normalize_lever,
)

NOW = datetime.now(timezone.utc)


def test_registry_is_valid_and_unique():
    boards = load_registry()
    assert len(boards) >= 20
    keys = {(board.ats, board.token) for board in boards}
    assert len(keys) == len(boards)
    assert all(board.ats in {"greenhouse", "lever", "ashby", "amazon"} for board in boards)
    names = {board.name for board in boards}
    assert "CloudSEK" in names
    assert "Paytm" in names


def test_greenhouse_normalization():
    board = CompanyBoard(name="CloudSEK", ats="greenhouse", token="cloudsek")
    data = {
        "jobs": [
            {
                "id": 42,
                "title": "Security Researcher - Intern",
                "absolute_url": "https://boards.greenhouse.io/cloudsek/jobs/42",
                "updated_at": "2026-12-21T10:00:00-05:00",
                "location": {"name": "Bengaluru, Karnataka, India"},
                "content": "&lt;p&gt;Hunt for threats with &lt;b&gt;Python&lt;/b&gt;.&lt;/p&gt;",
            }
        ]
    }
    jobs = normalize_greenhouse(board, data)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.source == "greenhouse"
    assert job.external_id == "cloudsek:42"
    assert job.company == "CloudSEK"
    assert job.location == "Bengaluru, Karnataka, India"
    assert job.url == "https://boards.greenhouse.io/cloudsek/jobs/42"
    assert "Hunt for threats with Python." == job.description
    assert job.posted_at == datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


def test_lever_normalization_adds_remote_marker():
    board = CompanyBoard(name="Meesho", ats="lever", token="meesho")
    data = [
        {
            "id": "abc",
            "text": "Data Analyst",
            "hostedUrl": "https://jobs.lever.co/meesho/abc",
            "applyUrl": "https://jobs.lever.co/meesho/abc/apply",
            "createdAt": 1766000000000,
            "workplaceType": "remote",
            "categories": {"location": "Bangalore", "commitment": "Full-time"},
            "descriptionPlain": "SQL and dashboards.",
            "lists": [{"content": "Python is a plus."}],
        }
    ]
    jobs = normalize_lever(board, data)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.source == "lever"
    assert job.employment_type == "Full-time"
    assert "Remote" in job.location
    assert job.url.endswith("/apply")
    assert "Python is a plus." in job.description
    assert job.posted_at is not None


def test_ashby_normalization_carries_level_and_salary():
    board = CompanyBoard(name="Atlan", ats="ashby", token="atlan")
    data = {
        "jobs": [
            {
                "id": "x1",
                "title": "AI Native Builder - Frontend",
                "location": "India",
                "isRemote": True,
                "employmentType": "FullTime",
                "publishedAt": "2026-12-20T08:00:00Z",
                "jobUrl": "https://jobs.ashbyhq.com/atlan/x1",
                "descriptionPlain": "React and TypeScript.",
                "compensation": {"compensationTierSummary": "₹20L – ₹30L"},
            }
        ]
    }
    jobs = normalize_ashby(board, data)
    job = jobs[0]
    assert job.source == "ashby"
    assert "Remote" in job.location
    assert job.employment_type == "FullTime"
    assert job.salary == "₹20L – ₹30L"
    assert job.posted_at == datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)


def test_amazon_normalization_reads_india_location_and_date():
    board = CompanyBoard(name="Amazon", ats="amazon", token="amazon")
    data = {
        "jobs": [
            {
                "id_icims": "12345",
                "title": "Data Center Security Intern",
                "location": "IN, MH, Mumbai",
                "posted_date": "December 14, 2026",
                "job_path": "/en/jobs/12345/data-center-security-intern",
                "description_short": "Join the data center security team.",
                "basic_qualifications": "Currently pursuing a degree.",
            }
        ]
    }
    jobs = normalize_amazon(board, data)
    job = jobs[0]
    assert job.source == "amazon"
    assert job.location == "Mumbai, India"
    assert job.url == "https://www.amazon.jobs/en/jobs/12345/data-center-security-intern"
    assert job.posted_at == datetime(2026, 12, 14, tzinfo=timezone.utc)
    assert "Currently pursuing a degree." in job.description


def test_adzuna_normalization_has_attribution_and_salary():
    data = {
        "results": [
            {
                "id": "6018094114",
                "title": "Product Intern",
                "company": {"display_name": "Manatal"},
                "location": {"display_name": "Bangalore, Karnataka"},
                "redirect_url": "https://adzuna.in/details/6018094114",
                "description": "Work with the product team.",
                "created": "2026-12-20T12:00:00Z",
                "contract_type": "contract",
                "salary_min": 20000,
                "salary_max": 30000,
            }
        ]
    }
    jobs = normalize_adzuna(data)
    job = jobs[0]
    assert job.source == "adzuna"
    assert job.attribution == "Jobs by Adzuna"
    assert job.company == "Manatal"
    assert job.url == "https://adzuna.in/details/6018094114"
    assert job.salary.startswith("₹")


def test_jooble_normalization_keeps_snippet_only():
    data = {
        "jobs": [
            {
                "id": "j1",
                "title": "SOC Analyst Intern",
                "company": "BlueShield",
                "location": "Mumbai",
                "snippet": "Monitor alerts <b>daily</b>.",
                "salary": "",
                "source": "example",
                "type": "Internship",
                "link": "https://in.jooble.org/jdp/j1",
                "updated": "2026-12-22T09:00:00",
            }
        ]
    }
    jobs = normalize_jooble(data)
    job = jobs[0]
    assert job.source == "jooble"
    assert job.attribution == "Jobs by Jooble"
    assert job.description == "Monitor alerts daily."
    assert job.employment_type == "Internship"


def test_jobicy_and_remoteok_normalization():
    jobicy = {
        "jobs": [
            {
                "id": 9,
                "jobTitle": "Security Analyst",
                "companyName": "Acme",
                "jobGeo": "Remote",
                "url": "https://jobicy.com/jobs/9",
                "jobDescription": "<p>SIEM and Linux.</p>",
                "jobLevel": "Senior",
                "jobType": ["Full-Time"],
                "pubDate": "2026-12-20T10:00:00+00:00",
                "salaryMin": 90000,
                "salaryMax": 120000,
                "salaryCurrency": "USD",
                "salaryPeriod": "yearly",
            }
        ]
    }
    j = normalize_jobicy(jobicy)[0]
    assert j.source == "jobicy"
    assert j.seniority == "Senior"
    assert j.salary == "$90k–120k/yr"
    assert j.attribution == "Jobicy"

    remoteok = [
        {"legal": "notice"},
        {
            "id": "r1",
            "position": "Backend Developer",
            "company": "RemoteCo",
            "location": "Worldwide",
            "url": "https://remoteok.com/remote-jobs/r1",
            "description": "<p>Python and FastAPI.</p>",
            "tags": ["python"],
            "date": "2026-12-21T10:00:00+00:00",
        },
    ]
    r = normalize_remoteok(remoteok)[0]
    assert r.source == "remoteok"
    assert r.url.startswith("https://remoteok.com/")
    assert r.attribution == "RemoteOK"


def test_fixture_provider_ranks_interns_for_an_internship_query():
    import asyncio

    collected = asyncio.run(collect_jobs(parse_intent("cybersecurity internship", "Mumbai"), "fixture"))
    assert collected.checked == {"fixtures"}
    report = rank_with_report(collected.jobs, ["python", "linux"], "cybersecurity internship", "Mumbai")
    assert report.jobs
    assert "Intern" in report.jobs[0]["title"]
    assert report.jobs[0]["source"] == "fixtures"


def test_auto_provider_never_substitutes_fixtures(monkeypatch):
    """With every source failing, `auto` returns nothing — no sample listings."""
    import asyncio

    from app.sources import SourceOutcome

    async def no_ats(intent):
        return SourceOutcome(failed={"greenhouse", "lever", "ashby"})

    async def no_agg(intent, include_remote=True):
        return SourceOutcome(failed={"jobicy", "remoteok"})

    monkeypatch.setattr("app.sources.fetch_ats", no_ats)
    monkeypatch.setattr("app.sources.fetch_aggregators", no_agg)
    collected = asyncio.run(collect_jobs(parse_intent("python developer", ""), "auto"))
    assert collected.jobs == []
    assert collected.checked == set()
    assert "fixtures" not in collected.checked
    assert collected.failed


def test_snippet_centres_on_the_matched_term():
    from app.services.jobs import _snippet

    description = ("Who are we? A very long company boilerplate. " * 8) + (
        "You will triage SIEM alerts and hunt threats with Python every day. " * 3
    )
    snippet = _snippet(description, ["python"], limit=120)
    assert "python" in snippet.lower()
    assert snippet.startswith("… ")

    short = _snippet("Short text.", ["python"])
    assert short == "Short text."
    fallback = _snippet("x" * 400, [])
    assert fallback.endswith("…") and len(fallback) <= 240


def test_board_cache_is_clearable():
    clear_board_cache()
    # Cache is an implementation detail; the public guard is that clearing is safe.
    assert fetch_fixture()

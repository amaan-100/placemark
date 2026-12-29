"""Aggregator and remote-feed connectors.

Adzuna and Jooble are licensed APIs with their own attribution rules; both are
optional and stay off until their keys are set. Jobicy and RemoteOK are keyless
supplements. No connector stores more than its terms allow and every listing
links back to the original posting. `fetch_fixture` is the test-only source.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..config import settings
from ..tools import fixture_jobs, html_to_text
from .ats import USER_AGENT, _parse_dt, _salary_text, _trim
from .base import RawJob, SourceOutcome

logger = logging.getLogger(__name__)


def _plain(value: Any) -> str:
    return html_to_text(str(value or ""))


# ---- Adzuna ---------------------------------------------------------------


def adzuna_enabled() -> bool:
    return bool(settings.adzuna_app_id and settings.adzuna_app_key)


def normalize_adzuna(data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        company = str(((item.get("company") or {}).get("display_name") or "")).strip() or "Unknown company"
        location = str(((item.get("location") or {}).get("display_name") or "")).strip() or "India"
        salary = _salary_text(item.get("salary_min"), item.get("salary_max"), "INR", "yearly")
        jobs.append(
            RawJob(
                source="adzuna",
                external_id=f"adzuna:{item.get('id')}",
                title=title,
                company=company,
                location=location,
                url=str(item.get("redirect_url") or ""),
                description=_trim(_plain(item.get("description"))),
                posted_at=_parse_dt(item.get("created")),
                employment_type=str(item.get("contract_type") or ""),
                salary=salary,
                attribution="Jobs by Adzuna",
                raw={"category": (item.get("category") or {}).get("label", "")},
            )
        )
    return jobs


async def fetch_adzuna(client: httpx.AsyncClient, intent) -> list[dict]:
    if not adzuna_enabled():
        return []
    what = intent.role_phrase if intent.role_terms else ("internship" if intent.seniority == "intern" else "fresher")
    if intent.seniority == "intern" and "intern" not in what:
        what = f"{what} internship"
    params: dict[str, Any] = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_app_key,
        "results_per_page": 50,
        "what": what,
        "max_days_old": 30,
        "sort_by": "date",
        "content-type": "application/json",
    }
    if intent.location_kind == "city" and intent.city and intent.city != "india":
        params["where"] = intent.city.title()
    url = f"https://api.adzuna.com/v1/api/jobs/{settings.adzuna_country}/search/1"
    response = await client.get(url, params=params)
    response.raise_for_status()
    return [job.as_dict() for job in normalize_adzuna(response.json())]


# ---- Jooble ---------------------------------------------------------------


def jooble_enabled() -> bool:
    return bool(settings.jooble_api_key)


def normalize_jooble(data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        jobs.append(
            RawJob(
                source="jooble",
                external_id=f"jooble:{item.get('id')}",
                title=title,
                company=str(item.get("company") or "").strip() or "Unknown company",
                location=str(item.get("location") or "").strip() or "Unspecified",
                url=str(item.get("link") or ""),
                description=_trim(_plain(item.get("snippet"))),
                posted_at=_parse_dt(item.get("updated")),
                employment_type=str(item.get("type") or ""),
                salary=str(item.get("salary") or "").strip(),
                attribution="Jobs by Jooble",
                raw={"source": item.get("source", "")},
            )
        )
    return jobs


async def fetch_jooble(client: httpx.AsyncClient, intent) -> list[dict]:
    if not jooble_enabled():
        return []
    keywords = intent.role_phrase if intent.role_terms else ("internship" if intent.seniority == "intern" else "fresher")
    if intent.seniority == "intern" and "intern" not in keywords:
        keywords = f"{keywords} internship"
    payload = {
        "keywords": keywords,
        "location": intent.city.title() if intent.city and intent.city != "india" else "",
        "page": 1,
    }
    response = await client.post(f"{settings.jooble_api_url.rstrip('/')}/{settings.jooble_api_key}", json=payload)
    response.raise_for_status()
    return [job.as_dict() for job in normalize_jooble(response.json())]


# ---- Jobicy (unified /api/jobs feed) ---------------------------------------


def normalize_jobicy(data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("jobTitle") or "").strip()
        if not title:
            continue
        description = _plain(item.get("jobDescription") or item.get("jobExcerpt"))
        industries = item.get("jobIndustry") or []
        if isinstance(industries, str):
            industries = [industries]
        types = item.get("jobType") or []
        if isinstance(types, str):
            types = [types]
        jobs.append(
            RawJob(
                source="jobicy",
                external_id=f"jobicy:{item.get('id')}",
                title=title,
                company=str(item.get("companyName") or "").strip() or "Unknown company",
                location=str(item.get("jobGeo") or "").strip() or "Remote",
                url=str(item.get("url") or ""),
                description=_trim(description),
                posted_at=_parse_dt(item.get("pubDate")),
                seniority=str(item.get("jobLevel") or ""),
                employment_type=", ".join(str(kind) for kind in types),
                salary=_salary_text(
                    item.get("salaryMin"),
                    item.get("salaryMax"),
                    str(item.get("salaryCurrency") or ""),
                    str(item.get("salaryPeriod") or ""),
                ),
                attribution="Jobicy",
                raw={"industries": [str(i) for i in industries][:3]},
            )
        )
    return jobs


async def fetch_jobicy(client: httpx.AsyncClient) -> list[dict]:
    response = await client.get(settings.jobs_jobicy_url, params={"count": 100})
    response.raise_for_status()
    return [job.as_dict() for job in normalize_jobicy(response.json())]


# ---- RemoteOK --------------------------------------------------------------


def normalize_remoteok(data: list) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data or []:
        if not isinstance(item, dict) or not item.get("id") or not item.get("position"):
            continue
        url = str(item.get("url") or "")
        if url and not url.startswith("http"):
            url = "https://remoteok.com" + url
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        jobs.append(
            RawJob(
                source="remoteok",
                external_id=f"remoteok:{item.get('id')}",
                title=str(item.get("position") or "").strip(),
                company=str(item.get("company") or "").strip() or "Unknown company",
                location=str(item.get("location") or "").strip() or "Remote",
                url=str(item.get("apply_url") or url),
                description=_trim(_plain(item.get("description"))),
                posted_at=_parse_dt(item.get("date") or item.get("epoch")),
                employment_type="",
                salary=_salary_text(item.get("salary_min"), item.get("salary_max"), "USD", "yearly"),
                attribution="RemoteOK",
                raw={"tags": [str(tag) for tag in tags][:6]},
            )
        )
    return jobs


async def fetch_remoteok(client: httpx.AsyncClient) -> list[dict]:
    response = await client.get(settings.jobs_api_url_2)
    response.raise_for_status()
    return [job.as_dict() for job in normalize_remoteok(response.json())]


# ---- Test fixture (only when JOBS_PROVIDER=fixture) ------------------------


def fetch_fixture() -> list[dict]:
    """Deterministic listings for tests; production never calls this."""
    now = datetime.now(timezone.utc)
    jobs: list[RawJob] = []
    for index, item in enumerate(fixture_jobs()):
        jobs.append(
            RawJob(
                source="fixtures",
                external_id=f"fixture:{item['id']}",
                title=str(item.get("title") or "Untitled role"),
                company=str(item.get("company") or "Unknown company"),
                location=str(item.get("location") or "Remote"),
                url=str(item.get("url") or ""),
                description=str(item.get("description") or item.get("title") or ""),
                skills=list(item.get("skills") or []),
                posted_at=now - timedelta(days=1 + index),
                seniority="Internship" if "intern" in str(item.get("title") or "").lower() else "",
                employment_type="Internship",
                deadline=item.get("deadline"),
                raw={},
            )
        )
    return [job.as_dict() for job in jobs]


# ---- Orchestration ---------------------------------------------------------


async def fetch_aggregators(intent, include_remote: bool = True) -> SourceOutcome:
    outcome = SourceOutcome()
    timeout = settings.jobs_api_timeout_seconds
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    async def run(name: str, coro_factory):
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
                rows = await coro_factory(client)
            outcome.ok.add(name)
            outcome.jobs.extend(rows)
        except Exception:  # noqa: BLE001 - one source must not fail the search
            logger.warning("job_source_failed", extra={"agent": "job", "source": name})
            outcome.failed.add(name)

    import asyncio

    tasks = []
    if adzuna_enabled():
        tasks.append(run("adzuna", lambda client: fetch_adzuna(client, intent)))
    if jooble_enabled():
        tasks.append(run("jooble", lambda client: fetch_jooble(client, intent)))
    if include_remote:
        tasks.append(run("jobicy", lambda client: fetch_jobicy(client)))
        tasks.append(run("remoteok", lambda client: fetch_remoteok(client)))
    if tasks:
        await asyncio.gather(*tasks)
    return outcome

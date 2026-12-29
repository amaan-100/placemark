import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..job_intent import (
    _location_fit,
    _sort_key,
    apply_llm_fit,
    dedupe_jobs,
    level_label,
    parse_intent,
    rank_with_report,
)
from ..job_rerank import rerank_jobs
from ..models import Job, Resume, utcnow
from ..sources import collect_jobs

SORT_MODES = {"fit", "newest", "pay", "near"}


@dataclass
class SearchResult:
    source: str
    cached: bool
    jobs: list[dict] = field(default_factory=list)
    hidden: dict[str, int] = field(default_factory=dict)
    scanned: int = 0
    sources_checked: list[str] = field(default_factory=list)
    sources_failed: list[str] = field(default_factory=list)
    sort: str = "fit"
    reranked: bool = False


def _cache_cutoff():
    return utcnow() - timedelta(seconds=settings.jobs_cache_ttl_seconds)


def _cached_rows(db: Session, session_id: str, query: str, search_location: str = "") -> list[Job]:
    return list(
        db.scalars(
            select(Job)
            .where(
                Job.session_id == session_id,
                Job.query == query,
                Job.search_location == search_location,
                Job.fetched_at >= _cache_cutoff(),
            )
            .order_by(Job.id)
        )
    )


def _payload_from_rows(rows: list[Job]) -> list[dict]:
    payload: list[dict] = []
    for row in rows:
        raw = row.raw or {}
        fit = raw.get("_fit") or {}
        payload.append(
            {
                "id": row.id,
                "title": row.title,
                "company": row.company,
                "location": row.location,
                "url": row.url,
                "skills": row.skills or [],
                "deadline": row.deadline,
                "source": row.source,
                "description": row.description or "",
                "posted_at": row.posted_at,
                "seniority": row.seniority or "",
                "employment_type": row.employment_type or "",
                "salary": row.salary or "",
                "attribution": row.attribution or "",
                "raw": raw,
                "_stored_fit": fit.get("llm_fit"),
                "_stored_reason": fit.get("reason") or "",
                "_stored_missing": fit.get("missing") or [],
                "_stored_source": fit.get("source") or "template",
            }
        )
    return payload


_ROLE_WORDS = ("role", "responsibilit", "you will", "requirements", "qualification", "what you", "team")
_BOILERPLATE_WORDS = ("award", "funding", "investor", "about us", "who we are", "our mission")


def _snippet(description: str, keywords: list[str] | None = None, limit: int = 240) -> str:
    """A short excerpt, centred on where the description talks about the role.

    Job descriptions usually open with company boilerplate ("Who are we?").
    We look at each occurrence of a matched term and prefer a window that also
    reads like role text ("About the role", "You will…") over one that reads
    like a press release ("…won a Cybersecurity Award").
    """
    text = " ".join((description or "").split())
    if len(text) <= limit:
        return text
    low = text.lower()
    best: tuple[int, int, int] | None = None

    for keyword in keywords or []:
        term = str(keyword or "").strip().lower()
        if len(term) < 3:
            continue
        cursor = 0
        for _ in range(6):
            index = low.find(term, cursor)
            if index < 0:
                break
            cursor = index + len(term)
            start = max(0, index - 80)
            if start > 0:
                space = text.find(" ", start)
                start = space + 1 if 0 <= space < index else start
            end = min(len(text), start + limit - 6)
            window = low[start:end]
            score = 1 + window.count(term)
            score += 2 * sum(1 for word in _ROLE_WORDS if word in window)
            score -= sum(1 for word in _BOILERPLATE_WORDS if word in window)
            if best is None or score > best[0]:
                best = (score, start, end)

    if best is None:
        return text[: limit - 3].rstrip() + "…"
    _, start, end = best
    window = text[start:end].strip()
    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(text) else ""
    return f"{prefix}{window}{suffix}"


def _out(job: dict) -> dict:
    level_field = job.get("seniority") or ""
    # After ranking, `seniority` is a display label; before ranking (cached
    # payloads) it is a level code and needs mapping.
    label = level_field if level_field in {"Internship", "Entry-level", "Mid-level", "Senior", "Lead", "Leadership"} else level_label(level_field)
    return {
        "id": int(job.get("id") or 0),
        "title": job.get("title") or "",
        "company": job.get("company") or "",
        "location": job.get("location") or "",
        "url": job.get("url") or "",
        "skills": list(job.get("skills") or []),
        "deadline": job.get("deadline"),
        "match_score": int(job.get("match_score") or 0),
        "source": job.get("source") or "",
        "snippet": _snippet(job.get("description") or "", job.get("_snippet_keywords") or []),
        "posted_at": job.get("posted_at"),
        "seniority": label,
        "employment_type": job.get("employment_type") or "",
        "salary": job.get("salary") or "",
        "attribution": job.get("attribution") or "",
        "reasons": list(job.get("reasons") or []),
        "fit_reason": job.get("fit_reason") or "",
        "fit_source": job.get("fit_source") or "template",
        "matched_skills": list(job.get("matched_skills") or []),
        "missing_skills": list(job.get("missing_skills") or []),
        "pay_monthly_inr": job.get("pay_monthly_inr"),
        "pay_label": job.get("pay_label") or "",
    }


def _source_summary(names: set[str]) -> str:
    if not names:
        return "none"
    return "+".join(sorted(names))


def _ts(value: Any) -> float:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return 0.0
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return 0.0


def sort_jobs(jobs: list[dict], sort: str, query: str, location: str | None = None) -> list[dict]:
    """Order results for the selected view.

    - fit     best resume fit first (default)
    - newest  most recently posted first
    - pay     highest disclosed INR pay first; undisclosed pay goes last
    - near    closest location first (same city > remote > other India)
    """
    if sort == "newest":
        return sorted(
            jobs,
            key=lambda job: (-_ts(job.get("posted_at")), -int(job.get("match_score") or 0)),
        )
    if sort == "pay":
        return sorted(
            jobs,
            key=lambda job: (
                job.get("pay_monthly_inr") is None,
                -(int(job.get("pay_monthly_inr") or 0)),
                -int(job.get("match_score") or 0),
            ),
        )
    if sort == "near":
        intent = parse_intent(query, location)

        def near_key(job: dict) -> tuple[int, int]:
            _, points, _ = _location_fit(intent, job.get("location") or "")
            return (-points, -int(job.get("match_score") or 0))

        return sorted(jobs, key=near_key)
    return sorted(jobs, key=_sort_key)


def _persist(
    db: Session,
    session_id: str,
    query: str,
    search_location: str,
    jobs: list[dict],
) -> dict[tuple[str, str], Job]:
    if not jobs:
        return {}
    sources = {item["source"] for item in jobs}
    existing_rows = list(
        db.scalars(
            select(Job).where(Job.session_id == session_id, Job.source.in_(sources))
        )
    )
    existing = {(row.source, row.external_id): row for row in existing_rows}
    now = utcnow()
    result: dict[tuple[str, str], Job] = {}

    for item in jobs:
        key = (item["source"], item["external_id"])
        raw = dict(item.get("raw") or {})
        raw.pop("_skill_set", None)
        raw["_fit"] = {
            "llm_fit": item.get("_llm_fit"),
            "reason": item.get("fit_reason") or "",
            "source": item.get("fit_source") or "template",
            "matched": list(item.get("matched_skills") or []),
            "missing": list(item.get("missing_skills") or []),
        }
        values = {
            "query": query,
            "search_location": search_location,
            "title": item["title"],
            "company": item["company"],
            "location": item.get("location") or "Unspecified",
            "url": item.get("url") or "",
            "skills": item.get("skills") or [],
            "deadline": item.get("deadline"),
            "raw": raw,
            "fetched_at": now,
            "description": item.get("description") or "",
            "posted_at": item.get("posted_at"),
            "seniority": item.get("level") or item.get("seniority") or "",
            "employment_type": item.get("employment_type") or "",
            "salary": item.get("salary") or "",
            "attribution": item.get("attribution") or "",
        }
        row = existing.get(key)
        if row is None:
            row = Job(session_id=session_id, source=item["source"], external_id=item["external_id"], **values)
            db.add(row)
            existing[key] = row
        else:
            for field_name, value in values.items():
                setattr(row, field_name, value)
        result[key] = row

    db.commit()
    return result


def _restore_fit(job: dict) -> None:
    """Re-apply a stored rerank score on a cached result."""
    stored_fit = job.get("_stored_fit")
    if stored_fit is not None:
        apply_llm_fit(
            job,
            int(stored_fit),
            job.get("_stored_reason") or "",
            job.get("_stored_missing") or [],
        )
        return
    if job.get("_stored_source") == "ai":
        job["fit_source"] = "ai"
        job["fit_reason"] = job.get("_stored_reason") or job.get("fit_reason") or ""
        if job.get("_stored_missing"):
            job["missing_skills"] = list(job["_stored_missing"])[:4]


async def search_jobs(
    db: Session,
    session_id: str,
    query: str,
    resume: Resume,
    location: str | None = None,
    sort: str = "fit",
) -> SearchResult:
    facts = resume.facts or {}
    skills = list(facts.get("skills") or [])
    search_location = (location or "").strip()
    if sort not in SORT_MODES:
        sort = "fit"

    rows = _cached_rows(db, session_id, query, search_location)
    if rows:
        payload = _payload_from_rows(rows)
        report = rank_with_report(payload, skills, query, location or None)
        for job in report.jobs:
            _restore_fit(job)
        ordered = sort_jobs(report.jobs, sort, query, location or None)[: settings.jobs_max_results]
        return SearchResult(
            source=_source_summary({job["source"] for job in payload}),
            cached=True,
            jobs=[_out(job) for job in ordered],
            hidden=report.hidden,
            scanned=len(payload),
            sources_checked=sorted({job["source"] for job in payload}),
            sources_failed=[],
            sort=sort,
            reranked=any(job.get("fit_source") == "ai" for job in payload),
        )

    intent = parse_intent(query, location)
    collected = await collect_jobs(intent, settings.jobs_provider)
    if not collected.jobs and not collected.checked:
        # Every live source was unreachable — say so instead of showing sample data.
        raise AppError(
            503,
            "jobs_unavailable",
            "No live job source responded. Check your connection or try again in a moment.",
        )
    deduped = dedupe_jobs(collected.jobs)
    report = rank_with_report(deduped, skills, query, location or None)
    pool = report.jobs[: max(settings.jobs_candidate_pool, settings.jobs_max_results)]

    reranked_used = False
    if settings.jobs_rerank_enabled and pool and settings.llm_enabled:
        try:
            mapping, meta = await asyncio.wait_for(
                rerank_jobs(resume.text or "", skills, pool, limit=settings.jobs_rerank_limit),
                timeout=settings.jobs_rerank_timeout_seconds,
            )
        except asyncio.TimeoutError:
            mapping, meta = {}, {"used": False}
        if mapping:
            reranked_used = bool(meta.get("used", True))
            for index, entry in mapping.items():
                if not 0 <= index < len(pool):
                    continue
                apply_llm_fit(
                    pool[index], int(entry["fit"]), entry.get("reason", ""), entry.get("missing")
                )
                pool[index]["_llm_fit"] = int(entry["fit"])
            pool.sort(key=_sort_key)

    row_map = _persist(db, session_id, query, search_location, pool)
    ordered = sort_jobs(pool, sort, query, location or None)[: settings.jobs_max_results]

    out: list[dict] = []
    for job in ordered:
        row = row_map.get((job["source"], job["external_id"]))
        if row is not None:
            job["id"] = row.id
        out.append(_out(job))

    raw_sources = {job["source"] for job in deduped}
    checked = set(collected.checked) | raw_sources
    return SearchResult(
        source=_source_summary(raw_sources),
        cached=False,
        jobs=out,
        hidden=report.hidden,
        scanned=len(deduped),
        sources_checked=sorted(checked),
        sources_failed=sorted(collected.failed),
        sort=sort,
        reranked=reranked_used,
    )

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..job_intent import dedupe_jobs, level_label, parse_intent, rank_with_report
from ..models import Job, Resume, utcnow
from ..sources import collect_jobs


@dataclass
class SearchResult:
    source: str
    cached: bool
    jobs: list[dict] = field(default_factory=list)
    hidden: dict[str, int] = field(default_factory=dict)
    scanned: int = 0
    sources_checked: list[str] = field(default_factory=list)
    sources_failed: list[str] = field(default_factory=list)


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
    return [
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
            "raw": row.raw or {},
        }
        for row in rows
    ]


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
    }


def _source_summary(names: set[str]) -> str:
    if not names:
        return "none"
    if names == {"mock_fallback"}:
        return "mock_fallback"
    return "+".join(sorted(names))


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
        values = {
            "query": query,
            "search_location": search_location,
            "title": item["title"],
            "company": item["company"],
            "location": item.get("location") or "Unspecified",
            "url": item.get("url") or "",
            "skills": item.get("skills") or [],
            "deadline": item.get("deadline"),
            "raw": item.get("raw") or {},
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


async def search_jobs(
    db: Session,
    session_id: str,
    query: str,
    resume: Resume,
    location: str | None = None,
) -> SearchResult:
    facts = resume.facts or {}
    skills = list(facts.get("skills") or [])
    search_location = (location or "").strip()

    rows = _cached_rows(db, session_id, query, search_location)
    if rows:
        payload = _payload_from_rows(rows)
        report = rank_with_report(payload, skills, query, location or None)
        visible = report.jobs[: settings.jobs_max_results]
        return SearchResult(
            source=_source_summary({job["source"] for job in payload}),
            cached=True,
            jobs=[_out(job) for job in visible],
            hidden=report.hidden,
            scanned=len(payload),
            sources_checked=sorted({job["source"] for job in payload}),
            sources_failed=[],
        )

    intent = parse_intent(query, location)
    collected = await collect_jobs(intent, settings.jobs_provider)
    deduped = dedupe_jobs(collected.jobs)
    report = rank_with_report(deduped, skills, query, location or None)
    visible = report.jobs[: settings.jobs_max_results]
    row_map = _persist(db, session_id, query, search_location, visible)

    out: list[dict] = []
    for job in visible:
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
    )

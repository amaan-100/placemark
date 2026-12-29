"""Job sources: public employer boards, licensed aggregators, remote feeds.

Production (`JOBS_PROVIDER=auto`) only returns real listings: if every source
is unreachable the service raises `jobs_unavailable` instead of substituting
sample data. `JOBS_PROVIDER=fixture` is the deterministic test-only path.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..config import settings
from .aggregators import (
    adzuna_enabled,
    fetch_aggregators,
    fetch_fixture,
    fetch_jobicy,
    jooble_enabled,
)
from .ats import clear_board_cache, fetch_ats, load_registry
from .base import RawJob, SourceOutcome

__all__ = [
    "CollectedJobs",
    "RawJob",
    "SourceOutcome",
    "clear_board_cache",
    "collect_jobs",
    "enabled_source_names",
    "load_registry",
]


@dataclass
class CollectedJobs:
    jobs: list[dict] = field(default_factory=list)
    checked: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)


async def _jobicy_only() -> SourceOutcome:
    """`live` mode: Jobicy only, no fallback."""
    import httpx

    outcome = SourceOutcome()
    headers = {"User-Agent": "Placemark/2.0 (student job search)", "Accept": "application/json"}
    try:
        async with httpx.AsyncClient(
            timeout=settings.jobs_api_timeout_seconds, follow_redirects=True, headers=headers
        ) as client:
            rows = await fetch_jobicy(client)
        outcome.ok.add("jobicy")
        outcome.jobs.extend(rows)
    except Exception:  # noqa: BLE001
        outcome.failed.add("jobicy")
    return outcome


def enabled_source_names() -> list[str]:
    """Human-readable names of the sources that are configured."""
    names = ["greenhouse", "lever", "ashby", "amazon"] if settings.jobs_ats_enabled else []
    if adzuna_enabled():
        names.append("adzuna")
    if jooble_enabled():
        names.append("jooble")
    if settings.jobs_remote_enabled:
        names.extend(["jobicy", "remoteok"])
    return names


async def collect_jobs(intent, provider: str) -> CollectedJobs:
    collected = CollectedJobs()
    if provider == "fixture":
        collected.jobs = fetch_fixture()
        collected.checked = {"fixtures"}
        return collected

    if provider == "live":
        outcome = await _jobicy_only()
        collected.jobs = outcome.jobs
        collected.checked = outcome.ok
        collected.failed = outcome.failed
        return collected

    include_remote = settings.jobs_remote_enabled and provider in ("auto", "multi")
    ats_outcome = await fetch_ats(intent) if settings.jobs_ats_enabled else SourceOutcome()
    agg_outcome = (
        await fetch_aggregators(intent, include_remote=include_remote)
        if provider in ("auto", "multi")
        else SourceOutcome()
    )
    collected.jobs = [*ats_outcome.jobs, *agg_outcome.jobs]
    collected.checked = ats_outcome.ok | agg_outcome.ok
    collected.failed = ats_outcome.failed | agg_outcome.failed
    # No synthetic fallback: when nothing answered, the service reports it.
    return collected

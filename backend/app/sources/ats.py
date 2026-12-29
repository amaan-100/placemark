"""Public employer job-board connectors (Greenhouse, Lever, Ashby, Amazon Jobs).

These are the documented, keyless JSON endpoints that power companies' own
careers pages. Lever's postings API notes that published postings may be
scraped by third parties; for every board we keep the employer's apply URL and
never present the posting as our own. No login, no anti-bot bypass.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from ..config import BASE_DIR, settings
from ..tools import html_to_text
from .base import RawJob, SourceOutcome

logger = logging.getLogger(__name__)

USER_AGENT = "Placemark/2.0 (student job search; +https://place-mark.vercel.app)"
REGISTRY_PATH = BASE_DIR / "data" / "companies.json"
SUPPORTED_ATS = {"greenhouse", "lever", "ashby", "amazon"}
MAX_DESCRIPTION_CHARS = 6000

_GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
_LEVER_URL = "https://api.lever.co/v0/postings/{token}?mode=json"
_ASHBY_URL = "https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true"


@dataclass(frozen=True)
class CompanyBoard:
    name: str
    ats: str
    token: str
    region: str = "in"


def load_registry(path=None) -> list[CompanyBoard]:
    source = path or REGISTRY_PATH
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("job_registry_unreadable", extra={"agent": "job"})
        return []
    boards: list[CompanyBoard] = []
    for item in data.get("companies", []):
        if not isinstance(item, dict):
            continue
        ats = str(item.get("ats") or "").strip().lower()
        token = str(item.get("token") or "").strip()
        name = str(item.get("name") or "").strip()
        if ats not in SUPPORTED_ATS or not token or not name:
            continue
        boards.append(CompanyBoard(name=name, ats=ats, token=token, region=str(item.get("region") or "in")))
    return boards


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        stamp = float(value)
        if stamp > 1e12:
            stamp /= 1000.0
        try:
            return datetime.fromtimestamp(stamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return _parse_dt(float(text))
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _salary_text(minimum: Any, maximum: Any, currency: str = "", period: str = "") -> str:
    def _fmt(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return ""
        if number >= 1000:
            return f"{number / 1000:.0f}k"
        return f"{number:.0f}"

    low, high = _fmt(minimum), _fmt(maximum)
    if not low and not high:
        return ""
    symbol = {"USD": "$", "INR": "₹", "EUR": "€", "GBP": "£"}.get((currency or "").upper(), "")
    suffix = {"yearly": "/yr", "monthly": "/mo", "hourly": "/hr"}.get((period or "").lower(), "")
    value = f"{low}–{high}" if low and high and low != high else (low or high)
    return f"{symbol}{value}{suffix}".strip()


def _trim(text: str) -> str:
    cleaned = re.sub(r"\s+([.,;:!?)])", r"\1", " ".join((text or "").split()))
    return cleaned[:MAX_DESCRIPTION_CHARS]


def html_rich_to_text(value: object) -> str:
    """Plain text from HTML that may arrive escaped once (Greenhouse does this)."""
    import html as _html

    return html_to_text(_html.unescape(str(value or "")))


def normalize_greenhouse(board: CompanyBoard, data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        location = ((item.get("location") or {}).get("name") or "").strip() or "Unspecified"
        description = html_rich_to_text(item.get("content"))
        jobs.append(
            RawJob(
                source="greenhouse",
                external_id=f"{board.token}:{item.get('id')}",
                title=title,
                company=board.name,
                location=location,
                url=str(item.get("absolute_url") or ""),
                description=_trim(description),
                posted_at=_parse_dt(item.get("updated_at") or item.get("first_published")),
                skills=[],
                employment_type="",
                raw={
                    "board": board.token,
                    "departments": [
                        d.get("name") for d in (item.get("departments") or []) if isinstance(d, dict)
                    ][:3],
                },
            )
        )
    return jobs


def normalize_lever(board: CompanyBoard, data: list) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("text") or "").strip()
        if not title:
            continue
        categories = item.get("categories") or {}
        location = str(categories.get("location") or "").strip() or "Unspecified"
        workplace = str(item.get("workplaceType") or "").lower()
        if workplace == "remote" and "remote" not in location.lower():
            location = f"{location} / Remote"
        description = str(item.get("descriptionPlain") or "") or html_rich_to_text(item.get("description"))
        for block in item.get("lists") or []:
            if isinstance(block, dict):
                description += "\n" + html_rich_to_text(block.get("content"))
        jobs.append(
            RawJob(
                source="lever",
                external_id=f"{board.token}:{item.get('id')}",
                title=title,
                company=board.name,
                location=location,
                url=str(item.get("applyUrl") or item.get("hostedUrl") or ""),
                description=_trim(description),
                posted_at=_parse_dt(item.get("createdAt")),
                employment_type=str(categories.get("commitment") or ""),
                raw={"board": board.token},
            )
        )
    return jobs


def normalize_ashby(board: CompanyBoard, data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        location = str(item.get("location") or "").strip()
        if item.get("isRemote") and "remote" not in location.lower():
            location = f"{location} / Remote" if location else "Remote"
        for extra in item.get("secondaryLocations") or []:
            extra_name = extra.get("location") if isinstance(extra, dict) else str(extra)
            if extra_name:
                location = f"{location}; {extra_name}" if location else str(extra_name)
        description = str(item.get("descriptionPlain") or "") or html_rich_to_text(item.get("descriptionHtml"))
        compensation = item.get("compensation") or {}
        salary = str(compensation.get("compensationTierSummary") or "") if isinstance(compensation, dict) else ""
        jobs.append(
            RawJob(
                source="ashby",
                external_id=f"{board.token}:{item.get('id')}",
                title=title,
                company=board.name,
                location=location or "Remote",
                url=str(item.get("jobUrl") or item.get("applyUrl") or ""),
                description=_trim(description),
                posted_at=_parse_dt(item.get("publishedAt")),
                seniority="",
                employment_type=str(item.get("employmentType") or ""),
                salary=salary,
                raw={"board": board.token},
            )
        )
    return jobs


def normalize_amazon(board: CompanyBoard, data: dict) -> list[RawJob]:
    jobs: list[RawJob] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        raw_location = str(item.get("location") or "").strip()
        parts = [part.strip() for part in raw_location.split(",") if part.strip()]
        if len(parts) >= 2 and parts[0] == "IN":
            location = f"{parts[-1]}, India"
        else:
            location = raw_location or "Unspecified"
        description = " ".join(
            part
            for part in (
                html_rich_to_text(item.get("description_short")),
                html_rich_to_text(item.get("basic_qualifications")),
                html_rich_to_text(item.get("preferred_qualifications")),
            )
            if part
        )
        path = str(item.get("job_path") or "")
        if not path and item.get("id"):
            path = f"/en/jobs/{item.get('id')}"
        url = f"https://www.amazon.jobs{path}" if path.startswith("/") else path
        jobs.append(
            RawJob(
                source="amazon",
                external_id=f"amazon:{item.get('id_icims') or item.get('id')}",
                title=title,
                company=board.name,
                location=location,
                url=url,
                description=_trim(description),
                posted_at=_parse_dt(item.get("posted_date")),
                employment_type=str(item.get("employment_type") or item.get("job_schedule_type") or ""),
                raw={"board": "amazon"},
            )
        )
    return jobs


# ---- fetching with a short in-process board cache -------------------------

_BOARD_CACHE: dict[tuple[str, str], tuple[float, list[dict]]] = {}


def clear_board_cache() -> None:
    _BOARD_CACHE.clear()


async def _fetch_board_json(client: httpx.AsyncClient, ats: str, token: str) -> Any:
    if ats == "greenhouse":
        response = await client.get(_GREENHOUSE_URL.format(token=quote(token)))
    elif ats == "lever":
        response = await client.get(_LEVER_URL.format(token=quote(token)))
    elif ats == "ashby":
        response = await client.get(_ASHBY_URL.format(token=quote(token)))
    else:
        raise ValueError(f"Unsupported ATS: {ats}")
    response.raise_for_status()
    return response.json()


async def _fetch_board(
    client: httpx.AsyncClient, board: CompanyBoard, semaphore: asyncio.Semaphore
) -> tuple[bool, list[dict]]:
    key = (board.ats, board.token)
    cached = _BOARD_CACHE.get(key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return True, cached[1]

    data = None
    for attempt in range(3):
        async with semaphore:
            try:
                data = await _fetch_board_json(client, board.ats, board.token)
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if (status == 429 or status >= 500) and attempt < 2:
                    await asyncio.sleep(1.0 * (attempt + 1))
                    continue
                logger.warning(
                    "job_board_failed",
                    extra={"agent": "job", "ats": board.ats, "board": board.token, "status": status},
                )
                return False, []
            except Exception:  # noqa: BLE001 - one bad board must not fail the search
                if attempt == 0:
                    await asyncio.sleep(0.4)
                    continue
                logger.warning(
                    "job_board_failed", extra={"agent": "job", "ats": board.ats, "board": board.token}
                )
                return False, []
    if data is None:
        return False, []

    if board.ats == "greenhouse":
        jobs = normalize_greenhouse(board, data)
    elif board.ats == "lever":
        jobs = normalize_lever(board, data)
    else:
        jobs = normalize_ashby(board, data)

    rows = [job.as_dict() for job in jobs]
    _BOARD_CACHE[key] = (now + settings.jobs_board_cache_seconds, rows)
    return True, rows


async def _fetch_amazon(
    client: httpx.AsyncClient, board: CompanyBoard, query: str
) -> list[dict]:
    params = {
        "base_query": query,
        "country": "IND",
        "result_limit": 50,
        "sort": "recent",
    }
    response = await client.get(settings.jobs_amazon_url, params=params)
    response.raise_for_status()
    data = response.json()
    return [job.as_dict() for job in normalize_amazon(board, data)]


def _board_semaphores() -> dict[str, asyncio.Semaphore]:
    """Bound concurrency per ATS host; slow/fragile hosts get fewer slots."""
    limit = max(1, settings.jobs_board_concurrency)
    return {
        "greenhouse": asyncio.Semaphore(min(4, limit)),
        "lever": asyncio.Semaphore(min(3, limit)),
        "ashby": asyncio.Semaphore(min(4, limit)),
    }


async def warm_job_boards(registry: list[CompanyBoard] | None = None) -> int:
    """Fetch every registered board once so the first search is fast.

    Called as a background task at startup; respects the same cache TTL and
    concurrency limits as a normal search.
    """
    boards = registry if registry is not None else load_registry()
    regular = [board for board in boards if board.ats != "amazon"]
    if not regular:
        return 0
    semaphores = _board_semaphores()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    async with httpx.AsyncClient(
        timeout=settings.jobs_board_timeout_seconds, follow_redirects=True, headers=headers
    ) as client:
        results = await asyncio.gather(
            *(_fetch_board(client, board, semaphores[board.ats]) for board in regular),
            return_exceptions=True,
        )
    return sum(1 for result in results if isinstance(result, tuple) and result[0])


async def fetch_ats(intent, registry: list[CompanyBoard] | None = None) -> SourceOutcome:
    """Fan out over every registered board in parallel (cached for a few minutes)."""
    boards = registry if registry is not None else load_registry()
    outcome = SourceOutcome()
    if not boards or not settings.jobs_ats_enabled:
        return outcome

    semaphores = _board_semaphores()
    timeout = settings.jobs_board_timeout_seconds
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
        regular = [board for board in boards if board.ats != "amazon"]
        amazon_boards = [board for board in boards if board.ats == "amazon"]

        async def run_regular(board: CompanyBoard) -> tuple[CompanyBoard, bool, list[dict]]:
            try:
                ok, rows = await asyncio.wait_for(
                    _fetch_board(client, board, semaphores[board.ats]), timeout=timeout * 2 + 6
                )
            except Exception:  # noqa: BLE001
                ok, rows = False, []
            return board, ok, rows

        results = await asyncio.gather(*(run_regular(board) for board in regular))

        ok_by_provider: dict[str, int] = {}
        fail_by_provider: dict[str, int] = {}
        for board, ok, rows in results:
            if ok:
                ok_by_provider[board.ats] = ok_by_provider.get(board.ats, 0) + 1
                outcome.jobs.extend(rows)
            else:
                fail_by_provider[board.ats] = fail_by_provider.get(board.ats, 0) + 1
        for ats in set(ok_by_provider) | set(fail_by_provider):
            # A provider only counts as failed when every one of its boards failed.
            if ok_by_provider.get(ats, 0) > 0:
                outcome.ok.add(ats)
            else:
                outcome.failed.add(ats)

        if amazon_boards and settings.jobs_amazon_enabled:
            if intent.seniority == "intern":
                query = "intern"
            elif intent.role_terms:
                query = intent.role_phrase
            elif intent.seniority == "entry":
                query = "fresher"
            else:
                query = ""
            if query:
                for board in amazon_boards:
                    try:
                        rows = await asyncio.wait_for(_fetch_amazon(client, board, query), timeout=timeout + 2)
                        outcome.ok.add("amazon")
                        outcome.jobs.extend(rows)
                    except Exception:  # noqa: BLE001
                        logger.warning("job_amazon_failed", extra={"agent": "job"})
                        outcome.failed.add("amazon")

    if not outcome.ok:
        outcome.failed.discard("")
    return outcome


"""Job query understanding and explainable ranking.

The old ranker counted substring hits over one concatenated blob, which let a
"CISO — Japan" posting be the top result for "cybersecurity internship". This
module turns the query and location into an intent, classifies each listing
(level, location eligibility, freshness) and scores only the listings that are
actually relevant to a student.

Every decision is explainable: a job that is kept carries reasons, and a job
that is dropped carries one of four reasons (`stale`, `seniority`, `location`,
`role`) so the UI can report what was hidden instead of pretending it did not
exist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from .job_pay import parse_pay
from .tools import SKILL_ALIASES, extract_skills

TOKEN_RE = re.compile(r"[a-z0-9+#.]+")

STOPWORDS = {
    "a",
    "an",
    "and",
    "at",
    "based",
    "for",
    "full",
    "in",
    "job",
    "jobs",
    "level",
    "me",
    "my",
    "near",
    "of",
    "on",
    "or",
    "part",
    "role",
    "roles",
    "the",
    "time",
    "to",
    "with",
    "work",
    "working",
}

INTERN_WORDS = {"intern", "interns", "internship", "internships", "co-op", "coop"}
ENTRY_WORDS = {
    "fresher",
    "freshers",
    "junior",
    "jr",
    "trainee",
    "apprentice",
    "graduate",
    "grad",
    "entry",
}
SENIOR_QUERY_WORDS = {
    "senior",
    "sr",
    "snr",
    "lead",
    "principal",
    "staff",
    "manager",
    "director",
    "head",
}

REMOTE_WORDS = ("remote", "anywhere", "worldwide", "work from home", "wfh", "distributed")

INDIA_CITIES = (
    "bengaluru",
    "bangalore",
    "mumbai",
    "hyderabad",
    "pune",
    "chennai",
    "new delhi",
    "delhi",
    "gurgaon",
    "gurugram",
    "noida",
    "kolkata",
    "ahmedabad",
    "jaipur",
    "indore",
    "chandigarh",
    "coimbatore",
    "kochi",
    "cochin",
    "thiruvananthapuram",
    "trivandrum",
    "bhubaneswar",
    "nagpur",
    "lucknow",
    "kanpur",
    "surat",
    "vadodara",
    "visakhapatnam",
    "vizag",
    "mysore",
    "mysuru",
    "mangalore",
    "mangaluru",
    "goa",
    "dehradun",
    "patna",
    "ranchi",
    "guwahati",
)

INDIA_STATES = (
    "karnataka",
    "maharashtra",
    "telangana",
    "tamil nadu",
    "haryana",
    "uttar pradesh",
    "west bengal",
    "gujarat",
    "kerala",
    "rajasthan",
    "madhya pradesh",
    "andhra pradesh",
    "odisha",
    "bihar",
    "jharkhand",
    "assam",
    "punjab",
)

# Words that, next to "remote", restrict a remote job to another country.
FOREIGN_REGION_WORDS = (
    "usa",
    "u.s.",
    "united states",
    "america",
    "canada",
    "uk",
    "united kingdom",
    "england",
    "emea",
    "europe",
    "eu",
    "germany",
    "france",
    "spain",
    "poland",
    "netherlands",
    "ireland",
    "sweden",
    "switzerland",
    "australia",
    "singapore",
    "japan",
    "brazil",
    "mexico",
    "philippines",
    "apac",
    "latam",
    "north america",
)

# Role-word expansions: a query for one word should still find the others.
ROLE_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "analyst": ("analysis", "analytics"),
    "analytics": ("analysis", "analyst"),
    "cybersecurity": (
        "security",
        "infosec",
        "soc",
        "threat",
        "vulnerability",
        "incident",
        "penetration",
        "detection",
        "phishing",
    ),
    "security": (
        "cybersecurity",
        "infosec",
        "soc",
        "threat",
        "vulnerability",
        "incident",
        "penetration",
        "detection",
        "phishing",
    ),
    "designer": ("design", "ux", "ui"),
    "developer": ("engineer", "engineering", "development"),
    "engineer": ("developer", "engineering"),
    "frontend": ("frontend", "front-end", "front end", "react", "ui"),
    "backend": ("backend", "back-end", "back end", "api", "server"),
    "fullstack": ("fullstack", "full-stack", "full stack"),
    "intern": ("internship", "new grad"),
    "internship": ("intern", "new grad"),
    "marketing": ("growth", "seo"),
    "sales": ("business development", "account executive"),
    "support": ("helpdesk", "service desk", "technical support"),
    "testing": ("qa", "quality assurance", "test"),
    "writer": ("writing", "content"),
}

INTERN_RE = re.compile(r"(?<![a-z0-9])(intern|interns|internship|internships|co-op|coop)(?![a-z0-9])")
EXEC_RE = re.compile(
    r"(?<![a-z0-9])(director|vp|vice president|chief|c[a-z]o|head of|president|founder|partner)(?![a-z0-9])"
)
LEAD_RE = re.compile(
    r"(?<![a-z0-9])(principal|staff|lead|architect|manager|supervisor)(?![a-z0-9])"
)
SENIOR_RE = re.compile(r"(?<![a-z0-9])(senior|sr\.?|snr)(?![a-z0-9])")
ENTRY_RE = re.compile(
    r"(?<![a-z0-9])(junior|jr\.?|trainee|apprentice|fresher|graduate|new grad|entry[- ]level|associate)(?![a-z0-9])"
)
INTERNSHIP_DESC_RE = re.compile(
    r"(internship|intern position|intern role|internship program|new grad|graduate program|"
    r"final[- ]year student|currently pursuing|students? (?:in|at) their)"
)
YEARS_RE = re.compile(r"(\d{1,2})\s*(?:\+|\s*-\s*\d{1,2})?\s*(?:years?|yrs?)\b")


@lru_cache(maxsize=4096)
def _word_pattern(term: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")


def _has_word(text: str, term: str) -> bool:
    if not term or term not in text:
        return False  # C-level substring check; most terms are absent
    return _word_pattern(term).search(text) is not None


_CITY_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(city) for city in INDIA_CITIES) + r")(?![a-z0-9])"
)
_STATE_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(state) for state in INDIA_STATES) + r")(?![a-z0-9])"
)


def _canonical(term: str) -> str:
    return SKILL_ALIASES.get(term, term)


@dataclass(frozen=True)
class QueryIntent:
    query: str
    location: str
    role_terms: tuple[str, ...]
    role_phrase: str
    seniority: str  # "intern" | "entry" | "senior"
    explicit_seniority: bool
    location_kind: str  # "" | "remote" | "city" | "text"
    city: str


@dataclass
class RankReport:
    jobs: list[dict] = field(default_factory=list)
    hidden: dict[str, int] = field(default_factory=dict)
    scanned: int = 0
    intent: QueryIntent | None = None


@dataclass(frozen=True)
class Verdict:
    ok: bool
    score: int = 0
    reason: str = ""
    reasons: tuple[str, ...] = ()
    level: str = ""
    matched_skills: tuple[str, ...] = ()
    missing_skills: tuple[str, ...] = ()


def _location_city(text: str) -> str:
    low = (text or "").lower()
    match = _CITY_RE.search(low)
    if match:
        city = match.group(1)
        return "bengaluru" if city == "bangalore" else city
    if "india" in low or low.strip() in {"in", "ind"} or _STATE_RE.search(low):
        return "india"
    return ""


def parse_intent(query: str, location: str | None = None) -> QueryIntent:
    raw_query = " ".join((query or "").split())
    raw_location = " ".join((location or "").split())
    low = raw_query.lower()
    tokens = TOKEN_RE.findall(low)

    if any(token in INTERN_WORDS for token in tokens):
        seniority, explicit = "intern", True
    elif any(token in ENTRY_WORDS for token in tokens):
        seniority, explicit = "entry", True
    elif any(token in SENIOR_QUERY_WORDS for token in tokens):
        seniority, explicit = "senior", True
    else:
        # Placemark's audience is students: with no level word, prefer early-career.
        seniority, explicit = "entry", False

    loc_low = raw_location.lower()
    city = _location_city(loc_low)
    if raw_location and any(word in loc_low for word in REMOTE_WORDS):
        location_kind, city = "remote", ""
    elif city:
        location_kind = "city"
    elif raw_location:
        location_kind = "text"
    elif any(word in low for word in REMOTE_WORDS):
        location_kind, city = "remote", ""
    else:
        location_kind, city = "", ""

    location_tokens = set(TOKEN_RE.findall(loc_low))
    if location_kind == "remote":
        location_tokens.add("remote")
    role_tokens: list[str] = []
    for token in tokens:
        if token in STOPWORDS or len(token) < 2:
            continue
        if token in INTERN_WORDS or token in ENTRY_WORDS or token in SENIOR_QUERY_WORDS:
            continue
        if location_tokens and token in location_tokens:
            continue
        if token in {"remote", "hybrid", "onsite", "on-site", "wfh"}:
            continue
        if token not in role_tokens:
            role_tokens.append(token)

    return QueryIntent(
        query=raw_query,
        location=raw_location,
        role_terms=tuple(role_tokens),
        role_phrase=" ".join(role_tokens) or low,
        seniority=seniority,
        explicit_seniority=explicit,
        location_kind=location_kind,
        city=city,
    )


def detect_level(
    title: str,
    description: str = "",
    seniority_field: str = "",
    employment_type: str = "",
) -> str:
    """Classify a listing's level from its title, type and level field."""
    t = (title or "").lower()
    et = (employment_type or "").lower()
    sf = (seniority_field or "").lower()

    if INTERN_RE.search(t) or "intern" in et or "intern" in sf:
        return "intern"
    if EXEC_RE.search(t) or any(word in sf for word in ("director", "executive", "c-level", "chief")):
        return "exec"
    if LEAD_RE.search(t) or any(word in sf for word in ("lead", "principal", "staff", "manager")):
        return "lead"
    if SENIOR_RE.search(t) or "senior" in sf:
        return "senior"
    if ENTRY_RE.search(t) or any(
        word in sf for word in ("entry", "junior", "graduate", "associate", "intern")
    ):
        return "entry"
    if "mid" in sf:
        return "mid"
    return "unspecified"


def level_label(level: str) -> str:
    return {
        "intern": "Internship",
        "entry": "Entry-level",
        "mid": "Mid-level",
        "senior": "Senior",
        "lead": "Lead",
        "exec": "Leadership",
        "unspecified": "",
    }.get(level, "")


_level_label = level_label


def min_years(description: str) -> int | None:
    """Lowest stated years-of-experience requirement, if any."""
    text = (description or "")[:2500].lower()
    if "year" not in text and "yr" not in text:
        return None
    found: list[int] = []
    for match in YEARS_RE.finditer(text):
        try:
            value = int(match.group(1))
        except ValueError:
            continue
        if 0 <= value <= 20:
            found.append(value)
    return min(found) if found else None


def _is_remote(low: str) -> bool:
    return any(word in low for word in REMOTE_WORDS)


def _is_india(low: str) -> bool:
    return (
        "india" in low
        or bool(_CITY_RE.search(low))
        or bool(_STATE_RE.search(low))
        or low.strip() in {"in", "ind"}
    )


def _is_worldwide(low: str) -> bool:
    return any(word in low for word in ("worldwide", "anywhere", "global", "work from anywhere"))


_REMOTE_FILLER = {
    "remote", "friendly", "first", "ok", "hybrid", "work", "from", "home", "wfh", "distributed",
    "position", "role", "job", "in", "or", "and", "based", "only", "preferred", "possible",
    "eligible", "flexible", "across", "the", "a", "an", "with", "within", "multiple", "locations",
    "location", "timezones", "timezone", "states", "state", "city", "area", "region", "travel",
    "req", "requirement", "partially", "fully", "optional", "possible", "offered", "enabled",
}


def _foreign_remote(low: str) -> bool:
    """A remote listing restricted to another country/region.

    "Remote" / "Remote - India" / "Worldwide" are open to an Indian candidate.
    Anything that still names a place after removing remote boilerplate
    ("Remote - USA", "San Francisco / Remote; New York") is treated as
    restricted elsewhere.
    """
    if _is_india(low) or _is_worldwide(low):
        return False
    if "apac" in low or "asia" in low:
        return False
    tokens = TOKEN_RE.findall(low)
    leftover = [token for token in tokens if token not in _REMOTE_FILLER and len(token) >= 2]
    return bool(leftover)


def _location_fit(intent: QueryIntent, job_location: str) -> tuple[bool, int, str]:
    low = (job_location or "").lower().strip()
    remote = _is_remote(low)
    india = _is_india(low)
    foreign_remote = remote and _foreign_remote(low)

    # Location is a gate first and a small tie-breaker afterwards: a clearly
    # better-fitting role in another Indian city must outrank a weaker one
    # that happens to share the candidate's city.
    if intent.location_kind == "":
        if remote:
            return True, 6, "Remote"
        if india:
            return True, 5, "India"
        return True, 3, ""

    if intent.location_kind == "remote":
        if not remote:
            return False, 0, ""
        return True, 8 if (india or not foreign_remote) else 6, "Remote"

    if intent.location_kind == "city":
        if intent.city == "india":
            if india:
                return True, 8, "India"
            if remote and not foreign_remote:
                return True, 6, "Remote"
            return False, 0, ""
        if intent.city and (intent.city in low):
            return True, 8, intent.city.title()
        if remote and not foreign_remote:
            return True, 6, "Remote"
        if india:
            return True, 4, "India"
        if not low:
            return True, 3, ""
        return False, 0, ""

    # Free-text location (a city outside India, a region, a country).
    if intent.location and intent.location.lower() in low:
        return True, 8, intent.location.title()
    if remote:
        return True, 5, "Remote"
    if not low:
        return True, 3, ""
    return False, 0, ""


SKILL_TEXT_LIMIT = 1400
_ROLE_TEXT_LIMIT = 1900
# Explicit requirement sections come first (in this order); if none exist we
# fall back to the earliest role/skills heading and read a longer window.
_REQUIREMENT_MARKERS = (
    "requirements",
    "qualifications",
    "must have",
    "must-have",
    "what you'll need",
    "what you need",
    "what we're looking for",
    "what we are looking for",
)
_ROLE_MARKERS = (
    "skills",
    "responsibilities",
    "key responsibilities",
    "about the role",
    "role overview",
    "you will",
)


def _skill_text(job: dict) -> str:
    """The part of a description most likely to name skills.

    Job boards put company boilerplate first ("Who are we? …") and skills are
    often mentioned only inside a "Requirements" or "Responsibilities" block.
    Reading only the head under-counts skills for those listings.
    """
    title = job.get("title") or ""
    desc = job.get("description") or ""
    low = desc.lower()
    for marker in _REQUIREMENT_MARKERS:
        index = low.find(marker)
        if index >= 0:
            return f"{title}\n{desc[index : index + SKILL_TEXT_LIMIT]}"
    start = None
    for marker in _ROLE_MARKERS:
        index = low.find(marker)
        if index >= 0 and (start is None or index < start):
            start = index
    if start is not None:
        return f"{title}\n{desc[start : start + _ROLE_TEXT_LIMIT]}"
    return f"{title}\n{desc[:SKILL_TEXT_LIMIT]}"


def _skills_of(job: dict) -> set[str]:
    """Canonical skill set for a listing.

    Extraction is the expensive part, so it is run lazily on a bounded window
    of the description and only for listings that already cleared the cheap
    gates.
    """
    if job.get("_skill_set") is not None:
        return job["_skill_set"]

    listed = {str(skill).strip().lower() for skill in (job.get("skills") or []) if str(skill).strip()}
    if not listed:
        listed = set(extract_skills(_skill_text(job), aspirational=False))
    job["_skill_set"] = listed
    return listed


def _role_points(intent: QueryIntent, job: dict) -> tuple[int, list[str]]:
    """Role relevance from cheap signals first; skill extraction stays lazy.

    Runs over every fetched listing, so it must not call `extract_skills` —
    only the listings that clear every gate pay for skill extraction later.
    """
    if not intent.role_terms:
        return 0, []
    title = (job.get("title") or "").lower()
    desc = (job.get("description") or "")[:2000].lower()
    listed = {str(skill).strip().lower() for skill in (job.get("skills") or []) if str(skill).strip()}
    points = 0
    matched: list[str] = []

    for term in intent.role_terms:
        canonical = _canonical(term)
        expansions = ROLE_EXPANSIONS.get(term, ())
        term_points = 0
        if _has_word(title, term) or _has_word(title, canonical):
            term_points = 20
        elif any(_has_word(title, expansion) for expansion in expansions):
            term_points = 16
        elif term in listed or canonical in listed:
            term_points = 12
        elif any(expansion in listed for expansion in expansions):
            term_points = 8
        elif len(term) >= 4 and _has_word(desc, term):
            term_points = 5
        elif any(len(expansion) >= 4 and _has_word(desc, expansion) for expansion in expansions):
            term_points = 4
        if term_points:
            matched.append(term)
            points += term_points

    return min(30, points), matched


def _recency(posted_at: datetime | None) -> tuple[bool, int, str]:
    if posted_at is None:
        return True, 2, ""
    if posted_at.tzinfo is None:
        posted_at = posted_at.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - posted_at
    days = max(0, age.days)
    if age > timedelta(days=45):
        return False, 0, ""
    if days <= 3:
        return True, 7, "Posted in the last 3 days"
    if days <= 14:
        return True, 5, f"Posted {days} days ago"
    if days <= 30:
        return True, 3, f"Posted {days} days ago"
    return True, 1, f"Posted {days} days ago"


def evaluate(
    job: dict, intent: QueryIntent, resume_skills: list[str], include_skills: bool = True
) -> Verdict:
    description = job.get("description") or ""
    level = detect_level(
        job.get("title") or "",
        description,
        job.get("seniority") or "",
        job.get("employment_type") or "",
    )
    level_reason = ""
    skills_reason = ""

    # 1. Freshness
    fresh, recency_points, recency_reason = _recency(job.get("posted_at"))
    if not fresh:
        return Verdict(False, reason="stale", level=level)

    # 2. Level gate
    target = intent.seniority
    if target == "intern":
        if level == "intern":
            level_points = 15
            level_reason = "Internship"
        elif level in ("exec", "lead", "senior"):
            return Verdict(False, reason="seniority", level=level)
        else:
            years = min_years(description)
            if years is not None and years >= 2:
                return Verdict(False, reason="seniority", level=level)
            if INTERNSHIP_DESC_RE.search(description.lower()):
                level_points = 10
                level_reason = "Early-career role"
            else:
                return Verdict(False, reason="seniority", level=level)
    elif target == "senior":
        if level == "intern":
            return Verdict(False, reason="seniority", level=level)
        level_points = 14 if level in ("senior", "lead", "exec") else 8
        if level in ("senior", "lead", "exec"):
            level_reason = level_label(level)
    else:  # entry (explicit or the student default)
        if level in ("exec", "lead", "senior"):
            return Verdict(False, reason="seniority", level=level)
        if level != "intern":
            years = min_years(description)
            if years is not None and years >= 3:
                return Verdict(False, reason="seniority", level=level)
        level_points = 15 if level == "intern" else (12 if level == "entry" else 8)
        if level == "intern":
            level_reason = "Internship"
        elif level == "entry":
            level_reason = "Entry-level"

    # 3. Location gate
    ok, location_points, location_reason = _location_fit(intent, job.get("location") or "")
    if not ok:
        return Verdict(False, reason="location", level=level)

    # 4. Role gate
    role_points, matched_roles = _role_points(intent, job)
    if intent.role_terms and role_points < 8:
        return Verdict(False, reason="role", level=level)
    role_reason = f'Role matches "{matched_roles[0]}"' if matched_roles else ""

    # 5. Skill coverage against the resume (canonical skill names only).
    # Fraction of the job's recognised skills the resume already has — a
    # listing that asks for eight things and overlaps two should not beat one
    # that asks for four and overlaps three.
    skill_points = 0
    matched_skills: list[str] = []
    missing_skills: list[str] = []
    if include_skills:
        job_skills = _skills_of(job)
        resume_set = {_canonical(str(skill).lower()) for skill in resume_skills}
        matched_skills = sorted(resume_set & job_skills)
        missing_skills = sorted(job_skills - resume_set)
        if job_skills:
            # Smooth the denominator for thin skill sets: matching 1 of 1
            # skill found should not be a perfect coverage score.
            coverage = len(matched_skills) / max(len(job_skills), 3)
            skill_points = min(40, round(32 * coverage) + min(8, len(matched_skills) * 2))
            if matched_skills:
                skills_reason = f"Skills {len(matched_skills)}/{len(job_skills)}: " + ", ".join(
                    matched_skills[:3]
                )
        else:
            skill_points = 2

    # Order matters: the first three are what the card shows.
    reasons = [
        reason
        for reason in (level_reason, role_reason, skills_reason, location_reason, recency_reason)
        if reason
    ]

    score = min(100, role_points + skill_points + level_points + location_points + recency_points)
    return Verdict(
        True,
        score=score,
        reasons=tuple(reasons),
        level=level,
        matched_skills=tuple(matched_skills),
        missing_skills=tuple(missing_skills),
    )


def _sort_key(job: dict) -> tuple:
    posted = job.get("posted_at")
    if isinstance(posted, str):
        try:
            posted = datetime.fromisoformat(posted.replace("Z", "+00:00"))
        except ValueError:
            posted = None
    stamp = 0.0
    if isinstance(posted, datetime):
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        stamp = posted.timestamp()
    return (-int(job.get("match_score") or 0), -stamp, str(job.get("company") or ""), str(job.get("title") or ""))


SKILL_RERANK_LIMIT = 60


def rank_with_report(
    jobs: list[dict], skills: list[str], goal: str, location: str | None = None
) -> RankReport:
    intent = parse_intent(goal, location)
    report = RankReport(scanned=len(jobs), intent=intent)
    hidden: dict[str, int] = {}

    # Pass 1: cheap gates (freshness, level, location, role) over every listing.
    candidates: list[tuple[Verdict, dict]] = []
    for job in jobs:
        verdict = evaluate(job, intent, [], include_skills=False)
        if not verdict.ok:
            hidden[verdict.reason] = hidden.get(verdict.reason, 0) + 1
            continue
        candidates.append((verdict, job))

    # Pass 2: only the best candidates pay for skill extraction and reranking.
    candidates.sort(key=lambda pair: _sort_key({**pair[1], "match_score": pair[0].score}))
    for _, job in candidates[:SKILL_RERANK_LIMIT]:
        verdict = evaluate(job, intent, skills, include_skills=True)
        if not verdict.ok:
            continue
        job_skills = _skills_of(job)
        extracted = sorted(job_skills)[:12]
        pay_monthly, pay_label = parse_pay(job.get("description") or "", job.get("salary") or "")
        label = level_label(verdict.level)
        if job_skills:
            covered = len(verdict.matched_skills)
            base = (
                f"Skill overlap {covered}/{len(job_skills)}"
                if covered
                else "No resume-skill overlap yet"
            )
        else:
            base = "Role keyword match"
        template_reason = f"{base} · {label}" if label else base
        report.jobs.append(
            {
                **job,
                "skills": extracted,
                "match_score": verdict.score,
                "reasons": list(verdict.reasons[:3]),
                "level": verdict.level,
                "seniority": label,
                "fit_reason": template_reason,
                "fit_source": "template",
                "matched_skills": list(verdict.matched_skills[:6]),
                "missing_skills": list(verdict.missing_skills[:4]),
                "pay_monthly_inr": pay_monthly,
                "pay_label": pay_label,
                # Used to centre the description snippet on what matched.
                "_snippet_keywords": [*intent.role_terms, *verdict.matched_skills],
            }
        )

    report.jobs.sort(key=_sort_key)
    report.hidden = hidden
    return report


def rank_jobs(jobs: list[dict], skills: list[str], goal: str, location: str | None = None) -> list[dict]:
    """Compatibility wrapper for the orchestrator: ranked, filtered jobs only."""
    return rank_with_report(jobs, skills, goal, location).jobs


RERANK_WEIGHT = 0.65


def apply_llm_fit(
    job: dict, llm_fit: int, reason: str = "", missing: list[str] | None = None
) -> None:
    """Blend the model's fit score with the deterministic score.

    Fit is the dominant term: the deterministic gates still decide *whether* a
    job is shown, the rerank decides *how well* it fits this resume.
    """
    deterministic = int(job.get("match_score") or 0)
    blended = round(RERANK_WEIGHT * max(0, min(100, int(llm_fit))) + (1 - RERANK_WEIGHT) * deterministic)
    job["match_score"] = max(0, min(100, blended))
    job["fit_source"] = "ai"
    if reason:
        job["fit_reason"] = reason[:160]
    if missing:
        cleaned = [str(item).strip().lower() for item in missing if str(item).strip()]
        if cleaned:
            job["missing_skills"] = cleaned[:4]


def dedupe_key(job: dict) -> tuple[str, str, str]:
    company = re.sub(r"[^a-z0-9]+", "", (job.get("company") or "").lower())[:60]
    title = re.sub(r"[^a-z0-9]+", "", (job.get("title") or "").lower())[:80]
    location = re.sub(r"[^a-z0-9]+", "", (job.get("location") or "").lower())[:40]
    return company, title, location


SOURCE_PRIORITY = {
    "greenhouse": 0,
    "lever": 0,
    "ashby": 0,
    "amazon": 0,
    "adzuna": 1,
    "jooble": 1,
    "jobicy": 2,
    "remoteok": 2,
    "mock_fallback": 3,
}


def dedupe_jobs(jobs: list[dict]) -> list[dict]:
    """Keep one copy of each posting; the employer-direct copy wins."""
    ordered = sorted(jobs, key=lambda job: SOURCE_PRIORITY.get(job.get("source", ""), 5))
    seen: set[tuple[str, str, str]] = set()
    kept: list[dict] = []
    for job in ordered:
        key = dedupe_key(job)
        if key in seen:
            continue
        seen.add(key)
        kept.append(job)
    return kept

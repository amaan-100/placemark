"""Grounding guards for generated documents.

Nothing generated may say something the candidate's resume does not say. Two
checks do that work:

* :func:`unsupported_claim` catches the *shapes* of invented experience —
  invented years, percentages, job titles, certifications, "led a team".
* :func:`traceable_resume` checks a generated resume line by line. Numbers,
  named entities, and skills have to exist in the source resume, and the
  skills that make the candidate relevant to the job have to survive.

Both checks are deliberately conservative. A line that cannot be proven is
dropped, not repaired. That means a generated document can be shorter and
plainer than the candidate wanted, but it cannot lie about them.
"""

from __future__ import annotations

import re

from .tools import SKILL_ALIASES, extract_skills

UNSUPPORTED_CLAIM_PATTERNS = (
    r"\b\d+(?:\.\d+)?\+?\s*(?:years?|yrs?|months?|%|percent)\b",
    r"\bprevious (?:role|position|job)\b",
    r"\b(?:led|managed|increased|reduced|improved|achieved|awarded|certified|promoted)\b",
    r"\bcertification\b",
    r"\bmission\b",
    r"\bexpert\b",
    # Employment that the resume does not describe. The company is not part of
    # the pattern, so a candidate who really did work somewhere can still pass.
    r"\b(?:worked|working|interned|employed|joined)\s+(?:at|for|by)\b",
    r"\b(?:intern|experience)\s+at\b",
)

# A candidate may describe themselves with these words only if the resume
# already used them, or if the word is part of the role they are applying for.
JOB_TITLE_WORDS = frozenset(
    {
        "administrator",
        "analyst",
        "architect",
        "associate",
        "consultant",
        "designer",
        "developer",
        "director",
        "engineer",
        "executive",
        "founder",
        "head",
        "intern",
        "lead",
        "manager",
        "officer",
        "president",
        "recruiter",
        "researcher",
        "scientist",
        "specialist",
        "technician",
    }
)

# Words that turn up at the start of a rewritten line without being a claim
# about the candidate's background. They are checked against the source resume
# only when they are not in this list.
COMMON_WORDS = frozenset(
    {
        "able",
        "also",
        "an",
        "and",
        "any",
        "api",
        "apis",
        "are",
        "as",
        "at",
        "available",
        "bachelor",
        "btech",
        "built",
        "can",
        "capable",
        "certified",
        "collaboration",
        "committed",
        "communication",
        "completed",
        "competent",
        "confident",
        "created",
        "creative",
        "currently",
        "dashboard",
        "dashboards",
        "database",
        "databases",
        "delivered",
        "degree",
        "deployment",
        "designed",
        "detail",
        "detail-oriented",
        "developed",
        "documentation",
        "do",
        "eager",
        "education",
        "effective",
        "efficient",
        "engineer",
        "experience",
        "experienced",
        "exposure",
        "familiar",
        "fast",
        "final",
        "flexible",
        "for",
        "forward-thinking",
        "from",
        "full-stack",
        "good",
        "graduated",
        "hands",
        "hands-on",
        "hard-working",
        "has",
        "have",
        "help",
        "helped",
        "implementation",
        "in",
        "including",
        "interested",
        "internship",
        "internships",
        "innovative",
        "is",
        "keen",
        "knowledge",
        "knowledgeable",
        "learned",
        "looking",
        "made",
        "maintained",
        "mentored",
        "motivated",
        "my",
        "of",
        "on",
        "opportunity",
        "or",
        "organized",
        "organised",
        "passionate",
        "platform",
        "platforms",
        "present",
        "proficient",
        "proficiency",
        "program",
        "programming",
        "project",
        "projects",
        "quality",
        "quick",
        "reliable",
        "responsible",
        "result-oriented",
        "seeking",
        "skill",
        "skills",
        "skilled",
        "software",
        "solid",
        "solution-oriented",
        "stack",
        "student",
        "strong",
        "summary",
        "system",
        "systems",
        "team-player",
        "teamwork",
        "testing",
        "the",
        "their",
        "thorough",
        "to",
        "tool",
        "tools",
        "used",
        "using",
        "versatile",
        "was",
        "web",
        "website",
        "websites",
        "with",
        "work",
        "worked",
        "working",
        "wrote",
        "year",
        "years",
    }
)

# Suffixes that mark an organisation, a school, or a product. A word with one
# of these is always treated as a name, even if it is an ordinary word.
_ORG_SUFFIXES = (
    "inc",
    "ltd",
    "llc",
    "llp",
    "corp",
    "corporation",
    "company",
    "technologies",
    "solutions",
    "labs",
    "laboratories",
    "systems",
    "group",
    "university",
    "college",
    "institute",
    "academy",
    "bank",
    "hospital",
    "foundation",
    "association",
)

# Section headings a generated resume may use. They are layout, not claims.
SECTION_HEADINGS = frozenset(
    {
        "accomplishments",
        "additional information",
        "achievements",
        "activities",
        "awards",
        "career history",
        "career objective",
        "certifications",
        "core expertise",
        "education",
        "employment",
        "experience",
        "highlights",
        "honors",
        "interests",
        "key achievements",
        "key projects",
        "key skills",
        "languages",
        "objective",
        "professional background",
        "professional experience",
        "professional summary",
        "profile",
        "projects",
        "publications",
        "references",
        "relevant experience",
        "relevant projects",
        "selected experience",
        "selected projects",
        "skills",
        "software skills",
        "summary",
        "summary of experience",
        "technical expertise",
        "technical skills",
        "training",
        "volunteering",
        "work experience",
    }
)

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
_ENTITY_CONTEXT = re.compile(r"\b(?:at|from|with|for|by)\s+([A-Z][\w&+#.-]*)")
_CAPITALISED = re.compile(r"\b[A-Z][A-Za-z0-9&+#.-]*\b")
_LIST_MARKER = re.compile(r"^(?:[-*•–—]|\d+[.)])\s+")


def unsupported_claim(text: str, source: str) -> str | None:
    """Return the first invented claim in ``text``, or ``None`` if it is clean."""
    low_source = (source or "").lower()
    for pattern in UNSUPPORTED_CLAIM_PATTERNS:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            claim = match.group(0).lower()
            if not re.search(rf"(?<![a-z]){re.escape(claim)}(?![a-z])", low_source):
                return claim
    return None


def clean_cover(value: str, resume: str) -> str | None:
    """Validate a generated cover note, or return ``None`` if it cannot be trusted."""
    text = value.strip().strip("`").strip().strip('"').strip()
    marker = text.lower().find("dear hiring team")
    if marker == -1:
        return None
    text = text[marker:].strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not 80 <= len(text) <= 3500:
        return None
    if re.search(r"\[(?:company|role|name|date)[^\]]*\]", text, re.IGNORECASE):
        return None
    if unsupported_claim(text, resume):
        return None
    return text


def _title_tokens(job: dict | None) -> set[str]:
    if not job:
        return set()
    title = str(job.get("title") or "")
    return {word.lower() for word in re.findall(r"[A-Za-z]+", title)}


def _job_entities(job: dict | None) -> set[str]:
    """Names the posting itself supplies: the role title and the company."""
    if not job:
        return set()
    found: set[str] = set()
    for key in ("title", "company"):
        value = str(job.get(key) or "")
        for word in re.findall(r"[A-Za-z0-9&+#.-]+", value):
            if len(word) > 1:
                found.add(word.lower())
    return found


def _looks_like_proper_noun(token: str) -> bool:
    """Does this token have the shape of a name rather than an ordinary word?"""
    if len(token) < 2:
        return False
    if not any(character.isalpha() for character in token):
        return False
    if token.isupper():
        return True
    if any(character.isupper() for character in token[1:]):
        return True
    return token.lower().endswith(_ORG_SUFFIXES)


def _entities(line: str) -> set[str]:
    """Capitalised words that could be a name, a place, or a product."""
    found: set[str] = set()
    for match in _CAPITALISED.finditer(line):
        token = match.group(0).strip(".,;:")
        if len(token) < 2:
            continue
        proper = _looks_like_proper_noun(token)
        if not proper and token.lower() in COMMON_WORDS:
            continue
        if line[: match.start()].strip() == "" and not proper:
            # First word of the line: usually a verb, not a name.
            continue
        found.add(token)
    for match in _ENTITY_CONTEXT.finditer(line):
        token = match.group(1).strip(".,;:")
        if len(token) >= 2 and token.lower() not in COMMON_WORDS:
            found.add(token)
    return found


def _is_heading(line: str) -> bool:
    stripped = line.strip().strip("#* ").lower().rstrip(":* ").strip()
    return stripped in SECTION_HEADINGS


def _heading_label(line: str) -> str:
    """The section name a line opens with, e.g. "skills" for "Skills: Python"."""
    label = line.strip().strip("#* ").split(":", 1)[0].strip().lower()
    return label


def _contact_header(source: str) -> list[str]:
    """The candidate's name and contact lines, taken from the source resume."""
    header: list[str] = []
    for raw in source.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            if header:
                break
            continue
        # A heading ends the contact block, including the inline form
        # ("Skills: Python, SQL") that a resume often uses.
        if _is_heading(line) or _heading_label(line) in SECTION_HEADINGS:
            break
        header.append(stripped)
        if len(header) >= 4:
            break
    return header


def _line_is_traceable(
    line: str,
    source_low: str,
    source_numbers: set[str],
    source_skills: set[str],
    allowed_titles: set[str],
    allowed_entities: set[str],
) -> bool:
    if unsupported_claim(line, source_low):
        return False

    for number in _NUMBER.findall(line):
        if number not in source_numbers:
            return False

    for skill in extract_skills(line):
        if skill not in source_skills:
            return False

    for word in JOB_TITLE_WORDS:
        if not re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", line.lower()):
            continue
        if word in source_low or word in allowed_titles:
            continue
        return False

    body = _LIST_MARKER.sub("", line.strip())
    for entity in _entities(body):
        low = entity.lower()
        if low in source_low or low in allowed_entities:
            continue
        return False

    return True


def _drop_empty_headings(lines: list[str]) -> list[str]:
    """Remove a heading that has nothing under it."""
    kept: list[str] = []
    for index, line in enumerate(lines):
        if not _is_heading(line):
            kept.append(line)
            continue
        has_content = False
        for later in lines[index + 1 :]:
            if _is_heading(later):
                break
            if later.strip():
                has_content = True
                break
        if has_content:
            kept.append(line)
    return kept


def traceable_resume(
    candidate: str,
    source: str,
    job: dict | None = None,
) -> str | None:
    """Keep only the lines of a generated resume that the source resume supports.

    Returns the surviving text, or ``None`` when the candidate is too far from
    the source to be trusted — in which case the caller falls back to the
    deterministic draft.
    """
    if not candidate or not source:
        return None

    source_low = source.lower()
    source_numbers = set(_NUMBER.findall(source))
    source_skills = set(extract_skills(source))
    allowed_titles = _title_tokens(job)
    allowed_entities = _job_entities(job)

    kept: list[str] = []
    for line in candidate.splitlines():
        if not line.strip():
            kept.append("")
            continue
        if _is_heading(line):
            kept.append(line.rstrip())
            continue
        if _line_is_traceable(
            line,
            source_low,
            source_numbers,
            source_skills,
            allowed_titles,
            allowed_entities,
        ):
            kept.append(line.rstrip())

    text = "\n".join(kept).strip()
    if not text:
        return None

    # The candidate's name and contact details belong at the top of a resume.
    # A rewrite that drops them is repaired rather than rejected.
    header = _contact_header(source)
    if header:
        existing = {line.strip() for line in text.splitlines()}
        missing = [line for line in header if line not in existing]
        if missing:
            text = "\n".join([*missing, "", text])

    # A heading with nothing under it is noise, not structure.
    text = "\n".join(_drop_empty_headings(text.splitlines())).strip()
    if not text:
        return None

    # A tailored resume may reorder and reword, but it may not quietly drop
    # the skills that make the candidate relevant to this role.
    job_skills = {
        SKILL_ALIASES.get(skill.lower(), skill.lower())
        for skill in ((job or {}).get("skills") or [])
        if isinstance(skill, str)
    }
    required = {skill for skill in source_skills if skill in job_skills}
    if required and not required.issubset(set(extract_skills(text))):
        return None

    original_length = len(source.strip())
    if original_length:
        ratio = len(text) / original_length
        if ratio < 0.25 or ratio > 1.5:
            return None

    return text


def numbered_draft_lines(draft: str) -> list[tuple[int, str]]:
    """(number, line) for each non-empty line of the draft, 1-based."""
    return [
        (number, line)
        for number, line in enumerate(
            (line for line in draft.splitlines() if line.strip()), start=1
        )
    ]


def parse_line_numbers(value: object) -> set[int] | None:
    """Read a model's list of flagged line numbers; None when it is not a list."""
    if not isinstance(value, list):
        return None
    numbers: set[int] = set()
    for item in value:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            numbers.add(item)
        elif isinstance(item, str) and item.strip().isdigit():
            numbers.add(int(item.strip()))
    return numbers


def drop_numbered_lines(draft: str, numbers: set[int]) -> str:
    """Remove the flagged non-empty lines. Headings are never dropped."""
    kept: list[str] = []
    number = 0
    for line in draft.splitlines():
        if line.strip():
            number += 1
            if number in numbers and not _is_heading(line):
                continue
        kept.append(line)
    return "\n".join(kept).strip()

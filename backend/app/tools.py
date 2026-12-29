import html
import json
import re
from pathlib import Path

import fitz

BASE = Path(__file__).resolve().parents[1]
MAX_PDF_PAGES = 30

SKILL_VOCABULARY = [
    # Languages and runtimes
    "python",
    "java",
    "javascript",
    "typescript",
    "go",
    "rust",
    "c",
    "c++",
    "c#",
    "ruby",
    "php",
    "kotlin",
    "swift",
    "scala",
    "r",
    "matlab",
    ".net",
    # Web and app frameworks
    "react",
    "next.js",
    "vue",
    "angular",
    "react native",
    "node.js",
    "express",
    "flask",
    "django",
    "fastapi",
    "spring boot",
    "flutter",
    "sql",
    "mysql",
    "postgresql",
    "mongodb",
    "redis",
    "linux",
    "kali",
    "networking",
    "cybersecurity",
    "security",
    "information security",
    "git",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "gcp",
    "terraform",
    "ansible",
    "devops",
    "siem",
    "splunk",
    "burp suite",
    "wireshark",
    "nmap",
    "metasploit",
    "owasp",
    "penetration testing",
    "incident response",
    "threat hunting",
    "firewall",
    "tcp/ip",
    "dns",
    "http",
    "bash",
    "powershell",
    "html",
    "css",
    "tailwind",
    "graphql",
    "rest",
    "ci/cd",
    "jenkins",
    "github actions",
    "nginx",
    "firebase",
    "microservices",
    "system design",
    "oop",
    "dsa",
    "pandas",
    "numpy",
    "spark",
    "kafka",
    "hadoop",
    "scikit-learn",
    "tensorflow",
    "pytorch",
    "machine learning",
    "deep learning",
    "nlp",
    "data analysis",
    "agile",
    "jira",
    "pytest",
    "jest",
    "selenium",
    "postman",
    "excel",
    "tableau",
    "power bi",
    "figma",
    "ui/ux",
    "seo",
    "content writing",
    "copywriting",
    "editing",
    "social media",
    "video editing",
    "customer service",
    "sales",
    "accounting",
    "bookkeeping",
    "project management",
    "product management",
    "communication",
    "leadership",
]

# Spellings that mean the same skill. Each maps to its entry in
# SKILL_VOCABULARY, so a resume that writes "NodeJS" and a posting that writes
# "Node.js" still meet on the same word.
SKILL_ALIASES: dict[str, str] = {
    "amazon web services": "aws",
    "apache hadoop": "hadoop",
    "apache kafka": "kafka",
    "apache spark": "spark",
    "c sharp": "c#",
    "csharp": "c#",
    "cpp": "c++",
    "data structures & algorithms": "dsa",
    "data structures and algorithms": "dsa",
    "dotnet": ".net",
    "express.js": "express",
    "expressjs": "express",
    "golang": "go",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "js": "javascript",
    "k8s": "kubernetes",
    "ml": "machine learning",
    "natural language processing": "nlp",
    "nextjs": "next.js",
    "node js": "node.js",
    "nodejs": "node.js",
    "object oriented programming": "oop",
    "object-oriented programming": "oop",
    "postgres": "postgresql",
    "powerbi": "power bi",
    "reactjs": "react",
    "rest api": "rest",
    "rest apis": "rest",
    "scikit learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "springboot": "spring boot",
    "tailwind css": "tailwind",
    "tailwindcss": "tailwind",
    "vuejs": "vue",
}

# Ordinary English words that are also skill names. They only count when the
# text presents them as a skill: on a skills-labelled line (or anywhere under a
# Skills heading), or as a standalone item in a comma-separated list. Elsewhere
# "the rest of my projects" or "go to market" would name a skill.
AMBIGUOUS_SKILLS = frozenset(
    {
        "c",
        "communication",
        "editing",
        "express",
        "go",
        "leadership",
        "r",
        "rest",
        "ruby",
        "rust",
        "sales",
        "security",
        "spark",
        "swift",
    }
)


def _skill_pattern_text(term: str) -> str:
    if term == ".net":
        # .NET and ASP.NET; a plain "net" is an ordinary word.
        return r"(?<![a-z0-9])(?:asp\.net|\.net)(?![a-z0-9])"
    if term == "js":
        # next.js and node.js are library names, not JavaScript.
        return r"(?<![a-z0-9.])js(?![a-z0-9])"
    if term == "c":
        # C, but not C++ or C#.
        return r"(?<![a-z0-9])c(?![a-z0-9+#])"
    return rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])"


def _skill_pattern(term: str) -> re.Pattern[str]:
    return re.compile(_skill_pattern_text(term))


# (canonical skill, pattern, only counted in a skill context)
_SKILL_MATCHERS: list[tuple[str, re.Pattern[str], bool]] = [
    (skill, _skill_pattern(skill), skill in AMBIGUOUS_SKILLS)
    for skill in SKILL_VOCABULARY
] + [
    (canonical, _skill_pattern(alias), False)
    for alias, canonical in SKILL_ALIASES.items()
]

_SKILL_PATTERN_BY_SKILL = {
    skill: _skill_pattern(skill) for skill in SKILL_VOCABULARY
}

_SKILL_LINE = re.compile(
    r"^(?P<label>[A-Za-z][A-Za-z /&+-]{0,30}?)\s*:\s*(?P<items>.+)$",
)

_SKILL_LINE_LABELS = frozenset(
    {
        "core skills",
        "key skills",
        "skills",
        "skillset",
        "stack",
        "technical skills",
        "technologies",
        "tools",
        "tools and technologies",
    }
)

_SKILL_LABEL_WORDS = re.compile(
    r"\b(?:skills?|technolog\w*|tools?|stack|languages?|frameworks?|librar\w*|competenc\w*)\b"
)

ASPIRATIONAL_MARKERS = (
    "interested in",
    "aspiring",
    "aiming to",
    "would like to",
    "want to",
    "hope to",
    "plan to",
    "seeking",
    "looking for",
    "career goal",
    "objective:",
    "learning",
    "currently learning",
    "eager to",
    "keen to",
    "strive to",
)

_LEARNING_GUARD = r"(?<!machine )(?<!deep )(?<!reinforcement )(?<!active )"


def _aspirational_pattern(marker: str) -> re.Pattern[str]:
    pattern = rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])"
    if marker == "learning":
        pattern = rf"{_LEARNING_GUARD}{pattern}"
    return re.compile(pattern)


_ASPIRATIONAL_PATTERNS = [_aspirational_pattern(marker) for marker in ASPIRATIONAL_MARKERS]

_CLAUSE_SPLIT = re.compile(r"(?<=[.!?])\s+")

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")


def html_to_text(value: str) -> str:
    return SPACE_RE.sub(" ", html.unescape(TAG_RE.sub(" ", value or ""))).strip()


def _is_aspirational(clause: str) -> bool:
    low = clause.lower()
    return any(pattern.search(low) for pattern in _ASPIRATIONAL_PATTERNS)


def non_aspirational_text(text: str) -> str:
    kept: list[str] = []
    for line in (text or "").splitlines():
        clauses = [clause for clause in _CLAUSE_SPLIT.split(line) if not _is_aspirational(clause)]
        cleaned = " ".join(clause.strip() for clause in clauses if clause.strip())
        if cleaned:
            kept.append(cleaned)
    return "\n".join(kept)


def _skill_label_items(line: str) -> str | None:
    """The items of a "Skills: a, b" style line, when the label names skills."""
    match = _SKILL_LINE.match(line.strip())
    if not match:
        return None
    label = match.group("label").strip().lower()
    if label in _SKILL_LINE_LABELS or _SKILL_LABEL_WORDS.search(label):
        return match.group("items")
    return None


def _skill_context_text(text: str) -> str:
    """The parts of a resume that present skills as skills.

    A labelled line ("Skills: Go, C++"), or any line under a Skills heading.
    Only the ambiguous skill words are restricted to this context.
    """
    context: list[str] = []
    in_skills_section = False
    for raw in text.splitlines():
        stripped = raw.strip()
        key = _canonical_section(stripped) if stripped else None
        if key is not None:
            in_skills_section = key == "skills"
            continue
        if in_skills_section:
            context.append(stripped)
            continue
        items = _skill_label_items(raw)
        if items is not None:
            context.append(items)
    return "\n".join(context).lower()


def _comma_list_items(text: str) -> set[str]:
    """Every comma-separated item on its own, lowercased.

    An unlabelled line such as "Python, Go, SQL" still lists Go as a skill.
    """
    items: set[str] = set()
    for line in text.splitlines():
        for chunk in line.split(","):
            item = re.sub(r"\s*\([^)]*\)\s*$", "", chunk.strip()).strip().lower()
            if item:
                items.add(item)
    return items


def _collapse_related(found: list[str]) -> list[str]:
    """Drop a skill when a longer found skill already names it.

    "Information Security" yields both "information security" and "security";
    the longer phrase is the one worth showing.
    """
    kept: list[str] = []
    for skill in found:
        pattern = _SKILL_PATTERN_BY_SKILL[skill]
        if any(other != skill and pattern.search(other) for other in found):
            continue
        kept.append(skill)
    return kept


def extract_skills(text: str, *, aspirational: bool = True) -> list[str]:
    """Canonical skills found in text.

    `aspirational=True` (the default, used for resumes) ignores clauses such
    as "learning Go" or "seeking a data role". Job descriptions use ordinary
    phrases like "looking for" and "learning", so callers extracting from a
    listing pass `aspirational=False`.
    """
    filtered = non_aspirational_text(text) if aspirational else (text or "")
    low = filtered.lower()
    context = _skill_context_text(filtered)
    comma_items = _comma_list_items(filtered)

    matched: set[str] = set()
    for canonical, pattern, needs_context in _SKILL_MATCHERS:
        if canonical in matched:
            continue
        if needs_context:
            if canonical in comma_items or pattern.search(context):
                matched.add(canonical)
        elif pattern.search(low):
            matched.add(canonical)

    found = [skill for skill in SKILL_VOCABULARY if skill in matched]
    return _collapse_related(found)


def _page_lines(page) -> list[tuple[float, float, float, float, str]]:
    """Group a page's words into lines with their bounding boxes."""
    words = page.get_text("words")
    if not words:
        return []
    buckets: dict[tuple[int, int], list] = {}
    for word in words:
        if len(word) < 8:
            continue
        key = (word[5], word[6])
        buckets.setdefault(key, []).append(word)
    lines: list[tuple[float, float, float, float, str]] = []
    for key in sorted(buckets):
        group = sorted(buckets[key], key=lambda word: word[7])
        text = " ".join(str(word[4]) for word in group).strip()
        if not text:
            continue
        x0 = min(word[0] for word in group)
        y0 = min(word[1] for word in group)
        x1 = max(word[2] for word in group)
        y1 = max(word[3] for word in group)
        lines.append((x0, y0, x1, y1, text))
    return lines


def _column_split(lines: list[tuple[float, float, float, float, str]]) -> float | None:
    """The x of the gutter between two text columns, or None on a single-column page.

    A two-column resume (a sidebar and a main column) is common. PyMuPDF's plain
    text output reads such a page row by row, interleaving the columns; this
    finds the gutter so the caller can read one column at a time instead.
    """
    if len(lines) < 6:
        return None
    left_edge = min(line[0] for line in lines)
    right_edge = max(line[2] for line in lines)
    if right_edge - left_edge < 120:
        return None

    split = (left_edge + right_edge) / 2
    for _ in range(4):
        left = [line for line in lines if line[2] <= split]
        right = [line for line in lines if line[0] >= split]
        if len(left) < 3 or len(right) < 3:
            return None
        max_left = max(line[2] for line in left)
        min_right = min(line[0] for line in right)
        if min_right - max_left < 8:
            return None
        next_split = (max_left + min_right) / 2
        if abs(next_split - split) < 1:
            break
        split = next_split
    return split


def _column_text(
    lines: list[tuple[float, float, float, float, str]], split: float
) -> str:
    """Read each column top to bottom, keeping full-width lines in place."""
    out: list[str] = []
    left_column: list[tuple[float, float, float, float, str]] = []
    right_column: list[tuple[float, float, float, float, str]] = []

    def flush() -> None:
        for line in sorted(left_column, key=lambda item: (item[1], item[0])):
            out.append(line[4])
        for line in sorted(right_column, key=lambda item: (item[1], item[0])):
            out.append(line[4])
        left_column.clear()
        right_column.clear()

    for line in sorted(lines, key=lambda item: (item[1], item[0])):
        x0, _y0, x1, _y1, text = line
        if x1 <= split:
            left_column.append(line)
        elif x0 >= split:
            right_column.append(line)
        else:
            flush()
            out.append(text)
    flush()
    return "\n".join(out)


def _extract_page_text(page) -> str:
    lines = _page_lines(page)
    split = _column_split(lines) if lines else None
    if split is None:
        return page.get_text()
    return _column_text(lines, split)


def extract_pdf(path: str) -> str:
    doc = fitz.open(path)
    try:
        if doc.needs_pass:
            raise ValueError("Encrypted PDFs are not supported.")
        if doc.page_count > MAX_PDF_PAGES:
            raise ValueError(f"PDF has too many pages (max {MAX_PDF_PAGES}).")
        return "\n".join(_extract_page_text(page) for page in doc).strip()
    finally:
        doc.close()


def resume_facts(text: str) -> dict:
    return {"skills": extract_skills(text), "raw_text": text}


def local_jobs() -> list[dict]:
    return json.loads((BASE / "data/mock_jobs.json").read_text(encoding="utf-8"))


def rank_jobs(jobs: list[dict], skills: list[str], goal: str, location: str | None = None) -> list[dict]:
    words = set(re.findall(r"[a-zA-Z0-9+#.-]{3,}", goal.lower()))
    loc_words = set(re.findall(r"[a-zA-Z0-9+#.-]{3,}", (location or "").lower()))
    ranked = []
    for job in jobs:
        text = " ".join(
            [
                job.get("title", ""),
                job.get("company", ""),
                job.get("location", ""),
                " ".join(job.get("skills", [])),
            ]
        ).lower()
        skill_hits = sum(1 for skill in skills if skill.lower() in text)
        goal_hits = sum(1 for word in words if word in text)
        location_hits = sum(1 for word in loc_words if word in text) if loc_words else 0
        base_score = skill_hits * 15 + goal_hits * 8 + location_hits * 10
        ranked.append({**job, "match_score": min(100, base_score)})
    return sorted(ranked, key=lambda item: item["match_score"], reverse=True)


SECTION_TITLES = {
    "about": "summary",
    "about me": "summary",
    "achievements": "achievements",
    "activities": "activities",
    "awards": "achievements",
    "certificates": "certifications",
    "certifications": "certifications",
    "core competencies": "skills",
    "core skills": "skills",
    "education": "education",
    "employment": "experience",
    "employment history": "experience",
    "experience": "experience",
    "honors": "achievements",
    "key skills": "skills",
    "languages": "languages",
    "licenses": "certifications",
    "objective": "summary",
    "profile": "summary",
    "professional experience": "experience",
    "professional summary": "summary",
    "projects": "projects",
    "publications": "publications",
    "references": "references",
    "relevant experience": "experience",
    "selected projects": "projects",
    "skills": "skills",
    "summary": "summary",
    "technical skills": "skills",
    "technologies": "skills",
    "tools": "skills",
    "training": "training",
    "volunteering": "activities",
    "work experience": "experience",
    "work history": "experience",
}

_SECTION_DISPLAY = {
    "achievements": "Achievements",
    "activities": "Activities",
    "certifications": "Certifications",
    "education": "Education",
    "experience": "Experience",
    "languages": "Languages",
    "projects": "Projects",
    "publications": "Publications",
    "references": "References",
    "skills": "Skills",
    "summary": "Summary",
    "training": "Training",
}

# Sections whose lines describe work the candidate did. Their lines can be
# reordered so the role-relevant work comes first, and the irrelevant ones can
# be dropped when something relevant is left to show.
_REORDERABLE_SECTIONS = frozenset({"achievements", "activities", "experience", "projects"})


def _canonical_section(title: str) -> str | None:
    key = title.strip().lower().rstrip(":").strip()
    return SECTION_TITLES.get(key)


def _split_sections(text: str) -> tuple[list[str], list[tuple[str, str, list[str]]]]:
    """Split resume text into a contact header and titled sections."""
    header: list[str] = []
    sections: list[tuple[str, str, list[str]]] = []
    current_title: str | None = None
    current_key: str | None = None
    current: list[str] = []

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        key = _canonical_section(stripped) if stripped else None
        if key is not None:
            if current_key is not None:
                sections.append((current_title or "", current_key, current))
            current_title = stripped.rstrip(":").strip()
            current_key = key
            current = []
            continue
        if current_key is None:
            header.append(line)
        else:
            current.append(line)

    if current_key is not None:
        sections.append((current_title or "", current_key, current))
    return header, sections


def _job_skills(job: dict) -> list[str]:
    """The skills the posting asks for, lowercased."""
    skills: list[str] = []
    for skill in job.get("skills") or []:
        if isinstance(skill, str) and skill.strip():
            skills.append(skill.strip().lower())
    return skills


def _job_terms(job: dict) -> list[str]:
    """Terms that make a resume line relevant to this posting."""
    terms = list(_job_skills(job))
    for word in re.findall(r"[a-z0-9+#.-]{3,}", (job.get("title") or "").lower()):
        if word not in terms:
            terms.append(word)
    return terms


def _term_matches(term: str, line_low: str) -> bool:
    if len(term) <= 3:
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", line_low))
    return term in line_low


def _skill_spellings(skill: str) -> list[str]:
    """The ways a skill may be written: its own, its canonical term, its aliases.

    Ambiguous spellings ("go", "rest") are left out on purpose: matching one
    against a whole resume would pick up the ordinary English word.
    """
    term = skill.strip().lower()
    canonical = SKILL_ALIASES.get(term, term)
    spellings = [term]
    if canonical != term and canonical not in AMBIGUOUS_SKILLS:
        spellings.append(canonical)
    for alias, target in SKILL_ALIASES.items():
        if (
            target == canonical
            and alias not in spellings
            and alias not in AMBIGUOUS_SKILLS
        ):
            spellings.append(alias)
    return spellings


def _has_skill(text_low: str, skill: str) -> bool:
    """Does the text already name this skill, in any of its spellings?"""
    return any(
        _skill_pattern(spelling).search(text_low)
        for spelling in _skill_spellings(skill)
    )


def _relevance(line: str, terms: list[str]) -> int:
    low = line.lower()
    return sum(1 for term in terms if _term_matches(term, low))


def _matching_job_skills(job: dict, resume_text: str) -> list[str]:
    """The posting's own skills the candidate already has, in posting order.

    The candidate's own spelling wins, so a skill the resume writes as
    "PostgreSQL" does not come back as "postgresql".
    """
    matched: list[str] = []
    for skill in job.get("skills") or []:
        if not isinstance(skill, str) or not skill.strip():
            continue
        label = skill.strip()
        if not _has_skill(resume_text.lower(), label):
            continue
        spelling = _source_spelling(label, resume_text)
        if spelling is not None:
            matched.append(spelling)
    return matched


def _source_spelling(label: str, text: str) -> str | None:
    """Find the skill in the text and return it as the text spells it."""
    for spelling in _skill_spellings(label):
        pattern = re.compile(_skill_pattern_text(spelling), re.IGNORECASE)
        match = pattern.search(text)
        if match:
            return match.group(0)
    if len(label) <= 3:
        return None
    # Fall back to a looser match for compound skills ("rest apis" -> "REST").
    loose = re.search(re.escape(label.split()[0]), text, re.IGNORECASE)
    return loose.group(0) if loose else None


def _split_items(lines: list[str]) -> list[list[str]]:
    """Group section lines into entries, keeping wrapped lines together."""
    items: list[list[str]] = []
    current: list[str] = []
    previous = ""
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            if current:
                items.append(current)
                current = []
            previous = ""
            continue
        starts_new = not current
        if current:
            indented = len(raw) - len(raw.lstrip()) >= 2
            continuation = indented or stripped[:1].islower()
            starts_new = not continuation and previous.rstrip().endswith((".", ":", "-"))
        if starts_new and current:
            items.append(current)
            current = []
        current.append(line)
        previous = line
    if current:
        items.append(current)
    return items


# The order a tailored resume reads best in: what the role needs first, the
# supporting detail after it.
_SECTION_ORDER = [
    "summary",
    "skills",
    "experience",
    "projects",
    "education",
    "certifications",
    "achievements",
    "activities",
    "training",
    "languages",
    "publications",
    "references",
]


def _order_sections(
    sections: list[tuple[str, str, list[str]]],
) -> list[tuple[str, str, list[str]]]:
    rank = {key: index for index, key in enumerate(_SECTION_ORDER)}

    def sort_key(entry: tuple[str, str, list[str]]) -> tuple[int, int]:
        _, key, _ = entry
        return (rank.get(key, len(_SECTION_ORDER)), 0)

    return sorted(sections, key=sort_key)


def _reorder_items(items: list[list[str]], terms: list[str]) -> list[list[str]]:
    scored = []
    for index, item in enumerate(items):
        score = max((_relevance(line, terms) for line in item), default=0)
        scored.append((-score, index, item))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [item for _, _, item in scored]


def _drop_irrelevant(items: list[list[str]], terms: list[str]) -> list[list[str]]:
    """Remove entries with no connection to the posting, if any relevant one is left."""
    scores = [max((_relevance(line, terms) for line in item), default=0) for item in items]
    if not any(scores):
        return items
    return [item for item, score in zip(items, scores) if score > 0]


def _reorder_skills_line(line: str, terms: list[str]) -> str:
    if "," not in line:
        return line
    head, _, tail = line.partition(":")
    if not tail.strip():
        head, tail = "", line
    items = [part.strip() for part in tail.split(",") if part.strip()]
    if len(items) < 2:
        return line
    scored = [(-_relevance(item, terms), index, item) for index, item in enumerate(items)]
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    ordered = [item for _, _, item in scored]
    return f"{head}: {', '.join(ordered)}" if head else ", ".join(ordered)


def _is_skill_list_line(line: str) -> bool:
    match = _SKILL_LINE.match(line.strip())
    if not match:
        return False
    label = match.group("label").strip().lower()
    if label in _SKILL_LINE_LABELS:
        return "," in match.group("items")
    # "Skills practiced:", "Technical skills:" and friends.
    if re.search(r"\b(?:skill|technolog|tool|stack)\w*\b", label):
        return "," in match.group("items")
    return False


def _pull_skill_lines(
    sections: list[tuple[str, str, list[str]]],
) -> tuple[list[tuple[str, str, list[str]]], list[str]]:
    """Move stray "Skills: a, b, c" lines into the skills section."""
    pulled: list[str] = []
    rebuilt: list[tuple[str, str, list[str]]] = []
    for title, key, lines in sections:
        kept = [line for line in lines if not _is_skill_list_line(line)]
        pulled.extend(line for line in lines if _is_skill_list_line(line))
        rebuilt.append((title, key, kept))
    if not pulled:
        return rebuilt, []
    for index, (title, key, lines) in enumerate(rebuilt):
        if key == "skills":
            rebuilt[index] = (title, key, lines + pulled)
            return rebuilt, []
    rebuilt.append(("Skills", "skills", pulled))
    return rebuilt, pulled


def _skill_items(line: str) -> set[str]:
    """The skills named on one line, however the line is labelled."""
    match = _SKILL_LINE.match(line.strip())
    payload = match.group("items") if match else line
    return {part.strip().lower() for part in payload.split(",") if part.strip()}


def _dedupe_skill_lines(lines: list[str]) -> list[str]:
    """Drop a skill list when another one already covers it."""
    kept: list[str] = []
    sets: list[set[str]] = []
    for line in lines:
        items = _skill_items(line)
        if items and any(items <= existing for existing in sets):
            continue
        if items:
            sets.append(items)
        kept.append(line)
    return kept


def tailored_resume(resume_text: str, job: dict) -> str:
    """Build a role-targeted resume draft from the uploaded resume.

    The draft reuses the candidate's own words. It reorders the sections and
    the entries inside them so the work that matches the posting comes first,
    drops entries with nothing to do with the posting, and leads with a
    summary line naming the role and the skills the two documents share.
    Nothing is invented.
    """
    header, sections = _split_sections(resume_text)
    sections, _ = _pull_skill_lines(sections)
    terms = _job_terms(job)
    matching = _matching_job_skills(job, resume_text)

    out: list[str] = [line for line in header if line.strip()]

    target = str(job.get("title") or "").strip()
    lead: list[str] = []
    if target and matching:
        lead.append(f"Targeting {target} - {', '.join(matching)}")
    elif target:
        lead.append(f"Targeting {target}")
    elif matching:
        lead.append(f"Relevant skills: {', '.join(matching)}")

    if not sections:
        body = [line for line in resume_text.splitlines() if line.strip()]
        if not body:
            return "\n".join(out).strip()
        if lead:
            out.extend(["", "Summary", *lead, ""])
        out.extend(body)
        return "\n".join(out).strip()

    # Lead with a summary that names the role and the shared skills.
    summary_lines = [
        line
        for title, key, lines in sections
        if key == "summary"
        for line in lines
        if line.strip()
    ]
    if lead:
        out.append("")
        out.append("Summary")
        out.extend(lead)
        out.extend(line for line in summary_lines if line.strip() not in lead)
        out.append("")

    ordered = _order_sections(sections)
    for title, key, lines in ordered:
        if key == "summary":
            continue
        display = _SECTION_DISPLAY.get(key, title or key.title())
        if key in _REORDERABLE_SECTIONS:
            items = _split_items(lines)
            items = _drop_irrelevant(_reorder_items(items, terms), terms)
            content = [line for item in items for line in item]
        elif key == "skills":
            content = _dedupe_skill_lines(
                [_reorder_skills_line(line, terms) for line in lines if line.strip()]
            )
        else:
            content = [line for line in lines if line.strip()]
        if not content:
            continue
        out.append(display)
        out.extend(content)
        out.append("")

    return "\n".join(out).strip()


def _render_resume(
    header: list[str],
    sections: list[tuple[str, str, list[str]]],
) -> str:
    out: list[str] = [line for line in header if line.strip()]
    for title, key, lines in sections:
        content = [line for line in lines if line.strip()]
        if not content:
            continue
        out.append("")
        out.append(_SECTION_DISPLAY.get(key, title or key.title()))
        out.extend(content)
    return "\n".join(out).strip()


def merge_deterministic_summary(grounded: str, fallback: str) -> str:
    """Give a generated resume the fallback's summary when the model dropped it.

    The guard can reject a summary line for a word it cannot trace. Rather
    than hand back a resume with no summary at all, the deterministic
    summary — the target role and the skills the two documents share — takes
    its place. It is built from the candidate's own words.
    """
    header, sections = _split_sections(grounded)
    _, fallback_sections = _split_sections(fallback)
    summary = next(
        (lines for _, key, lines in fallback_sections if key == "summary"),
        [],
    )
    summary = [line for line in summary if line.strip()]
    if not summary:
        return grounded

    for index, (title, key, lines) in enumerate(sections):
        if key != "summary":
            continue
        if any(line.strip() for line in lines):
            return grounded
        merged = list(sections)
        merged[index] = (title, key, summary)
        return _render_resume(header, merged)

    merged = [("Summary", "summary", summary), *sections]
    return _render_resume(header, merged)


def deterministic_document(resume_text: str, job: dict) -> tuple[str, str]:
    skills = resume_facts(resume_text)["skills"]
    relevant = [skill for skill in skills if skill in " ".join(job.get("skills", [])).lower()]
    cover = (
        f"Dear Hiring Team,\n\nI am interested in the {job['title']} opportunity at "
        f"{job['company']}. My background includes skills already present in my resume: "
        f"{', '.join(relevant or skills[:6]) or 'the experience described in my resume'}.\n\n"
        "I would welcome the opportunity to discuss how my existing experience can "
        "contribute to the role.\n\nRegards,\nCandidate"
    )
    return tailored_resume(resume_text, job), cover


def interview_question(goal: str) -> str:
    bank = [
        "Explain a security incident you would investigate first in a SOC and why.",
        "How would you identify whether a suspicious network connection is malicious?",
        "Tell me about a technical project you built and one challenge you solved.",
        "What is the difference between authentication and authorization?",
        "How would you safely investigate a phishing email?",
    ]
    return bank[sum(map(ord, goal or "")) % len(bank)]


def evaluate_answer(answer: str) -> tuple[int, str]:
    words = len(answer.split())
    terms = [
        "because",
        "example",
        "approach",
        "test",
        "risk",
        "monitor",
        "evidence",
        "mitigate",
    ]
    hits = sum(term in answer.lower() for term in terms)
    score = min(100, 35 + min(words, 40) + hits * 6)
    feedback = (
        "Good structure. Add a concrete example and explain your reasoning."
        if words >= 25
        else "Answer is too short. Give context, your approach, evidence, and outcome."
    )
    if score >= 80:
        feedback = (
            "Strong answer. Keep the reasoning concrete and connect it to measurable "
            "outcomes where your resume supports them."
        )
    return score, feedback


RUBRIC_WEIGHTS = {
    "relevance": 30,
    "structure": 25,
    "evidence": 25,
    "accuracy": 20,
}

WEAK_AREA_THRESHOLD = 60

INTERVIEW_FOCUS_QUESTIONS = {
    "evidence": [
        "Walk me through a specific project where you applied {goal} skills. "
        "What exactly did you do, and what was the outcome?",
        "Give a concrete example where your approach to {goal} changed after you "
        "saw data or test results.",
    ],
    "structure": [
        "Describe, step by step, how you would approach a typical {goal} task from "
        "start to finish.",
        "How do you decide what to do first when facing an unfamiliar {goal} problem?",
    ],
    "accuracy": [
        "Explain a core concept in {goal} and where people commonly get it wrong.",
        "What is the difference between two closely related ideas in {goal}, and when "
        "would you use each?",
    ],
    "relevance": [
        "Why do you want to work in {goal}, and which of your existing skills fits it best?",
        "Which part of {goal} do you find hardest, and how would you close that gap?",
    ],
}

GENERAL_INTERVIEW_QUESTIONS = [
    "Tell me about a technical project you built and one challenge you solved.",
    "How would you decide what to investigate first when a system behaves unexpectedly?",
    "Describe a time you had to learn something quickly to finish a task.",
]


def _clamp_score(value: float, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, int(round(value))))


def rubric_breakdown(answer: str, score: int) -> dict[str, int]:
    text = (answer or "").lower()
    words = len((answer or "").split())
    sentences = max(1, len([part for part in re.split(r"[.!?]", answer or "") if part.strip()]))
    sequence = sum(
        token in text
        for token in ("first", "then", "next", "finally", "because", "so that", "step")
    )
    evidence = sum(
        token in text
        for token in ("example", "log", "evidence", "test", "metric", "data", "measured")
    )
    digits = len(re.findall(r"\d", answer or ""))
    domain = sum(
        token in text
        for token in (
            "risk",
            "monitor",
            "mitigate",
            "approach",
            "hypothesis",
            "security",
            "incident",
            "network",
        )
    )

    raw = {
        "relevance": _clamp_score(35 + min(words, 60) * 0.5),
        "structure": _clamp_score(30 + sequence * 12 + min(sentences, 5) * 6 + min(words, 60) * 0.2),
        "evidence": _clamp_score(25 + evidence * 12 + min(digits, 6) * 4),
        "accuracy": _clamp_score(30 + domain * 9 + min(words, 80) * 0.25),
    }

    weight_total = sum(RUBRIC_WEIGHTS.values())
    weighted = sum(raw[dim] * RUBRIC_WEIGHTS[dim] for dim in raw) / weight_total
    if weighted <= 0:
        return {dim: _clamp_score(score) for dim in raw}
    factor = score / weighted
    return {dim: _clamp_score(value * factor) for dim, value in raw.items()}


def weak_dimensions(rubric: dict, threshold: int = WEAK_AREA_THRESHOLD) -> list[str]:
    if not rubric:
        return []
    weak = [dim for dim, value in rubric.items() if value < threshold]
    if not weak:
        return [min(rubric, key=rubric.get)]
    return sorted(weak, key=lambda dim: rubric.get(dim))


def merge_weak_areas(existing: list[str], new: list[str]) -> list[str]:
    merged = list(existing)
    for dim in new:
        if dim not in merged:
            merged.append(dim)
    return merged


def next_interview_question(goal: str, turn_index: int, weak_areas: list[str]) -> str:
    role = (goal or "the role").strip() or "the role"
    seed = sum(map(ord, role))
    focus = weak_areas[0] if weak_areas else None
    bank = INTERVIEW_FOCUS_QUESTIONS.get(focus)
    if bank:
        return bank[(turn_index + seed) % len(bank)].format(goal=role)
    return GENERAL_INTERVIEW_QUESTIONS[(turn_index + seed) % len(GENERAL_INTERVIEW_QUESTIONS)]

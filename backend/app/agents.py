import re
from typing import Any

from .config import settings
from .job_intent import rank_jobs
from .grounding import clean_cover as _clean_cover
from .grounding import (
    drop_numbered_lines,
    numbered_draft_lines,
    parse_line_numbers,
    traceable_resume,
)
from .providers.llm import complete_json, complete_text, fallback_meta
from .tools import (
    RUBRIC_WEIGHTS,
    SKILL_ALIASES,
    deterministic_document,
    evaluate_answer,
    interview_question,
    merge_deterministic_summary,
    next_interview_question,
    non_aspirational_text,
    resume_facts,
    rubric_breakdown,
)

RESUME_SYSTEM = (
    "You extract structured facts from resumes. Return only valid JSON. "
    "Use only information explicitly present in the resume. Never invent "
    "employers, dates, degrees, metrics, or skills. Include in \"skills\" only "
    "skills the candidate already has today. Ignore skills that appear only as "
    "interests, goals, or things the candidate wants to learn, is learning, or "
    "aspires to learn."
)

DOCUMENT_SYSTEM = (
    "You write truthful application documents. Use only facts explicitly "
    "present in the candidate's resume. Never invent experience, metrics, "
    "degrees, or skills. Return only valid JSON."
)

RESUME_AUDIT_SYSTEM = (
    "You audit a tailored resume draft against the candidate's original "
    "resume. Return only valid JSON."
)

QUESTION_SYSTEM = (
    "You are a technical interviewer. Ask one specific, answerable interview "
    "question for the target role. Return only the question. Do not explain "
    "your process."
)

EVALUATION_SYSTEM = (
    "You are a strict but constructive interview coach. Evaluate the answer "
    "for relevance, structure, evidence, and accuracy. Return only valid JSON. "
    "Do not explain your reasoning."
)

FOLLOWUP_SYSTEM = (
    "You are a technical interviewer continuing a mock interview. Ask one new "
    "follow-up question that targets the candidate's weak area and does not "
    "repeat an earlier question. Return only the question. Do not explain your "
    "process."
)


def _grounded_skills(
    payload: dict[str, Any],
    resume_text: str,
    deterministic: list[str],
) -> list[str]:
    low = non_aspirational_text(resume_text).lower()
    skills = list(deterministic)
    seen = set(skills)
    raw = payload.get("skills")
    if not isinstance(raw, list):
        return skills

    for item in raw[:40]:
        if not isinstance(item, str):
            continue
        skill = " ".join(item.lower().split())
        skill = SKILL_ALIASES.get(skill, skill)
        if not skill or len(skill) < 2 or len(skill) > 60 or skill in seen:
            continue
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(skill)}(?![a-z0-9])")
        if pattern.search(low):
            skills.append(skill)
            seen.add(skill)
    return skills[:24]


def _clean_summary(payload: dict[str, Any]) -> str | None:
    summary = payload.get("summary")
    if not isinstance(summary, str):
        return None
    cleaned = " ".join(summary.split())
    if not 30 <= len(cleaned) <= 500:
        return None
    return cleaned


def _clean_question(value: str) -> str | None:
    text = " ".join(value.replace("`", "").strip().strip('"').split())
    text = re.split(r"(?<=\?)\s+", text, maxsplit=1)[0].strip()
    if not text:
        return None
    if not text.endswith("?"):
        text = f"{text}?"
    if not 15 <= len(text) <= 400:
        return None
    return text


def _clean_score(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        score = int(value)
    elif isinstance(value, str):
        match = re.search(r"\d+", value)
        if not match:
            return None
        score = int(match.group(0))
    else:
        return None
    return max(0, min(100, score))


def _clean_feedback(value: Any) -> str | None:
    if isinstance(value, (list, tuple)):
        value = " ".join(str(item) for item in value if isinstance(item, str))
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    if not 20 <= len(cleaned) <= 1000:
        return None
    return cleaned


def _clean_rubric(value: Any, fallback: dict[str, int]) -> dict[str, int]:
    if not isinstance(value, dict):
        return dict(fallback)
    cleaned: dict[str, int] = {}
    for dimension in RUBRIC_WEIGHTS:
        score = _clean_score(value.get(dimension))
        cleaned[dimension] = score if score is not None else fallback.get(dimension, 0)
    return cleaned


class ResumeAgent:
    async def analyze(self, text: str) -> tuple[dict, dict[str, Any]]:
        facts = resume_facts(text)
        if not settings.llm_enabled:
            return facts, fallback_meta("disabled")

        prompt = (
            "Extract a concise candidate profile from the resume below.\n"
            "Return JSON with exactly these keys:\n"
            '- "summary": one or two sentences about the candidate\'s background.\n'
            '- "skills": an array of tools, languages, or domains the candidate '
            "already has and names in the resume.\n"
            "Include ONLY skills the candidate currently has. Ignore skills "
            "mentioned as interests, goals, or things they are learning or "
            "aspiring to learn.\n"
            "Do not include contact details. Do not invent anything.\n\n"
            f"RESUME:\n{text[:12000]}"
        )
        payload, meta = await complete_json(RESUME_SYSTEM, prompt, max_tokens=350)
        if not payload:
            return facts, meta

        facts["skills"] = _grounded_skills(payload, text, facts["skills"])
        summary = _clean_summary(payload)
        if summary:
            facts["summary"] = summary
        return facts, meta


class JobAgent:
    """Ranks fetched listings against the grounded skills on the resume."""

    def rank(
        self,
        jobs: list[dict],
        skills: list[str],
        goal: str,
        location: str | None = None,
    ) -> list[dict]:
        return rank_jobs(jobs, skills, goal, location)


async def _semantic_resume_audit(
    draft: str,
    source: str,
    job: dict,
    fallback: str,
) -> tuple[str, dict[str, Any]]:
    """Second grounding pass: ask the model which draft lines the resume does not support.

    The pattern guard is cheap and deterministic; this catches a rewritten
    line that keeps every number, name and skill but changes what the resume
    actually says. Flagged lines are dropped and the rest re-checked. When the
    model cannot answer, the pattern-approved draft is kept; when the drop
    costs the draft something it needs, the deterministic draft is used.
    """
    numbered = numbered_draft_lines(draft)
    if not numbered:
        return draft, {"used": False, "dropped": 0}
    listing = "\n".join(f"{number}: {line}" for number, line in numbered)
    prompt = (
        "You audit a tailored resume draft against the candidate's original "
        "resume.\n"
        "A line is supported when the original resume states the same fact. "
        "Rewording is fine; a new fact, a changed number, a skill the resume "
        "does not name, or a stronger claim than the resume makes is not.\n"
        "Below is the original resume, then the draft with every non-empty "
        "line numbered.\n"
        'Return JSON with one key, "unsupported": an array of the numbers of '
        "the draft lines that are NOT supported by the original resume. Do not "
        "list section headings or the candidate's name and contact lines. If "
        "every line is supported, return an empty array. Return only JSON.\n\n"
        f"ORIGINAL RESUME:\n{source[:12000]}\n\n"
        f"DRAFT (numbered):\n{listing[:8000]}"
    )
    payload, meta = await complete_json(RESUME_AUDIT_SYSTEM, prompt, max_tokens=500)
    if not payload:
        return draft, {**meta, "used": False, "dropped": 0}
    numbers = parse_line_numbers(payload.get("unsupported"))
    if numbers is None:
        return draft, {**meta, "used": False, "dropped": 0, "error": "invalid_output"}
    if not numbers:
        return draft, {**meta, "used": True, "dropped": 0}
    trimmed = drop_numbered_lines(draft, numbers)
    rechecked = traceable_resume(trimmed, source, job) if trimmed else None
    if not rechecked:
        # Dropping the flagged lines cost the draft something it needs (for
        # example every job-relevant skill). Use the deterministic draft.
        return fallback, {
            **meta,
            "used": True,
            "dropped": len(numbers),
            "fallback": True,
        }
    rechecked = merge_deterministic_summary(rechecked, fallback)
    return rechecked, {**meta, "used": True, "dropped": len(numbers)}


class DocumentAgent:
    """Writes the two documents a candidate sends with an application.

    Both documents are written against one job listing and one resume, in one
    request. The cover note is a short letter; the resume draft is the
    candidate's own resume reordered and tightened for this role. Every claim
    either way has to trace back to the resume.
    """

    async def draft(
        self,
        resume: str,
        job: dict,
    ) -> tuple[str, str, dict[str, Any]]:
        fallback_resume, fallback_cover = deterministic_document(resume, job)
        if not settings.llm_enabled:
            return fallback_resume, fallback_cover, fallback_meta("disabled")

        prompt = (
            "You write the two documents a candidate sends with a job "
            "application.\n"
            'Return a JSON object with exactly two string keys: "cover_note" '
            'and "resume_draft".\n\n'
            "The cover note:\n"
            "- Three short paragraphs.\n"
            '- Start exactly with "Dear Hiring Team," and end with "Sincerely," '
            "followed by the candidate's name only if it appears in the resume.\n\n"
            "The resume draft:\n"
            "- The candidate's resume, rewritten to target this job.\n"
            "- Use only facts explicitly present in the resume below. Never add "
            "an employer, date, degree, metric, certification, award, project, "
            "or skill that is not there.\n"
            "- Keep the candidate's real name, contact details, and education.\n"
            "- Lead with a short summary that names the skills from the resume "
            "that match this job.\n"
            "- Reorder the experience and projects so the ones that match the "
            "job's skills come first.\n"
            "- Tighten the wording of each line. Keep the candidate's meaning "
            "and every fact in it.\n"
            "- Drop lines that have nothing to do with this job.\n"
            "- Keep the section headings: Summary, Experience, Projects, "
            "Skills, Education.\n"
            "- Use plain newlines in the strings. No markdown, no bullet "
            "characters, no placeholders.\n\n"
            "Rules for both documents:\n"
            "- Never add years of experience, previous job titles, employers, "
            "metrics, certifications, awards, or company mission claims.\n"
            "- You may mention the target job title, company, and required "
            "skills, but do not claim the candidate has experience they do not "
            "have.\n"
            "- Do not count words, discuss these rules, or explain your "
            "process.\n\n"
            f"JOB TITLE: {job.get('title', '')}\n"
            f"COMPANY: {job.get('company', '')}\n"
            f"LOCATION: {job.get('location', '')}\n"
            f"JOB SKILLS: {', '.join(job.get('skills') or [])}\n"
            f"JOB DESCRIPTION:\n{(job.get('description') or '')[:1500]}\n\n"
            f"RESUME FACTS (verbatim):\n{resume[:12000]}"
        )
        payload, meta = await complete_json(
            DOCUMENT_SYSTEM,
            prompt,
            max_tokens=settings.llm_document_max_tokens,
        )
        if not payload:
            return fallback_resume, fallback_cover, meta

        cover = payload.get("cover_note")
        cleaned_cover = _clean_cover(cover, resume) if isinstance(cover, str) else None
        cover_used = cleaned_cover is not None
        if not cleaned_cover:
            cleaned_cover = fallback_cover

        tailored = payload.get("resume_draft")
        grounded_resume = (
            traceable_resume(tailored, resume, job)
            if isinstance(tailored, str)
            else None
        )
        resume_used = grounded_resume is not None
        semantic_meta: dict[str, Any] = {"used": False, "dropped": 0}
        if not grounded_resume:
            grounded_resume = fallback_resume
        else:
            # The guard may reject the model's summary line for a word it
            # cannot trace. The deterministic summary takes its place so the
            # draft still says what the role is.
            grounded_resume = merge_deterministic_summary(
                grounded_resume, fallback_resume
            )
            # Semantic pass: a line that keeps every checked fact but changes
            # what the resume says is caught here and dropped.
            grounded_resume, semantic_meta = await _semantic_resume_audit(
                grounded_resume, resume, job, fallback_resume
            )
            if semantic_meta.get("fallback"):
                resume_used = False

        return grounded_resume, cleaned_cover, {
            **meta,
            "used": cover_used and resume_used,
            "semantic": semantic_meta,
            "cover": {
                "used": cover_used,
                "error": None if cover_used else "invalid_output",
            },
            "resume": {
                "used": resume_used,
                "error": None if resume_used else "invalid_output",
            },
        }


class InterviewAgent:
    async def question(self, goal: str) -> tuple[str, dict[str, Any]]:
        fallback = interview_question(goal)
        if not settings.llm_enabled:
            return fallback, fallback_meta("disabled")

        prompt = (
            f"Target role: {goal}\n"
            "Ask one interview question that tests a relevant skill or scenario. "
            "It should be answerable in 60-90 seconds. Return only the question."
        )
        content, meta = await complete_text(QUESTION_SYSTEM, prompt, max_tokens=1200)
        if not content:
            return fallback, meta

        cleaned = _clean_question(content)
        if not cleaned:
            return fallback, {**meta, "used": False, "error": "invalid_output"}
        return cleaned, meta

    async def evaluate(
        self,
        goal: str,
        question: str,
        answer: str,
    ) -> tuple[int, str, dict[str, int], dict[str, Any]]:
        fallback_score, fallback_feedback = evaluate_answer(answer)
        fallback_rubric = rubric_breakdown(answer, fallback_score)
        if not settings.llm_enabled:
            return fallback_score, fallback_feedback, fallback_rubric, fallback_meta(
                "disabled"
            )

        prompt = (
            "Evaluate the candidate's answer using this rubric:\n"
            "- Relevance to the question: 30\n"
            "- Structure and clarity: 25\n"
            "- Evidence and concrete examples: 25\n"
            "- Technical accuracy: 20\n\n"
            'Return JSON with exactly two keys: "score" (integer 0-100), '
            '"feedback" (2-3 specific, actionable sentences), and "rubric" '
            "(an object scoring each of the four dimensions 0-100 using the keys "
            '"relevance", "structure", "evidence", "accuracy").\n\n'
            f"TARGET ROLE: {goal}\n"
            f"QUESTION: {question}\n"
            f"ANSWER:\n{answer[:5000]}"
        )
        payload, meta = await complete_json(
            EVALUATION_SYSTEM,
            prompt,
            max_tokens=800,
        )
        if not payload:
            return fallback_score, fallback_feedback, fallback_rubric, meta

        score = _clean_score(payload.get("score"))
        feedback = _clean_feedback(payload.get("feedback"))
        if score is None or feedback is None:
            return fallback_score, fallback_feedback, fallback_rubric, {
                **meta,
                "used": False,
                "error": "invalid_output",
            }
        rubric = _clean_rubric(payload.get("rubric"), rubric_breakdown(answer, score))
        return score, feedback, rubric, meta

    async def next_question(
        self,
        goal: str,
        transcript: list[dict[str, Any]],
        weak_areas: list[str],
    ) -> tuple[str, dict[str, Any]]:
        fallback = next_interview_question(goal, len(transcript), weak_areas)
        if not settings.llm_enabled:
            return fallback, fallback_meta("disabled")

        focus = ", ".join(weak_areas) or "overall depth"
        history = "\n".join(
            f"Q: {turn.get('question', '')}\nA: {turn.get('answer', '')}"
            for turn in transcript[-3:]
        )
        prompt = (
            f"Target role: {goal}\n"
            f"Focus on improving: {focus}\n"
            "Previous questions and answers:\n"
            f"{history or 'No previous turns yet.'}\n\n"
            "Ask one new follow-up question that probes the focus area and does not "
            "repeat an earlier question. It should be answerable in 60-90 seconds. "
            "Return only the question."
        )
        content, meta = await complete_text(FOLLOWUP_SYSTEM, prompt, max_tokens=1200)
        if not content:
            return fallback, meta

        cleaned = _clean_question(content)
        asked = {turn.get("question") for turn in transcript}
        if not cleaned or cleaned in asked:
            return fallback, {**meta, "used": False, "error": "invalid_output"}
        return cleaned, meta


class ApplicationAgent:
    def approval_required(self) -> bool:
        return True


class PlacementOrchestrator:
    def __init__(self) -> None:
        self.resume = ResumeAgent()
        self.jobs = JobAgent()
        self.docs = DocumentAgent()
        self.interview = InterviewAgent()
        self.applications = ApplicationAgent()


orchestrator = PlacementOrchestrator()

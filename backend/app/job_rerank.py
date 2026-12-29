"""LLM rerank of the top gated job candidates against the candidate's resume.

The deterministic pass is keyword- and coverage-based, so a same-city
operations role can outrank a better-fitting research internship. This pass
asks the configured model, once per search and over a small batch, how well
each shortlisted job actually fits the resume. It fails open: without a model
(or on any parse problem) the deterministic scores stand.
"""

from __future__ import annotations

import logging
from typing import Any

from .providers.llm import complete_json, fallback_meta

logger = logging.getLogger(__name__)

RERANK_SYSTEM = (
    "You assess how well a job posting fits one student's resume. Be strict and honest. "
    "Score 0-100 using only evidence in the resume and the job text: how many of the job's "
    "required skills the resume shows, how close the role and level are to the student's "
    "experience, and any gap that would clearly disqualify them. Do not reward company "
    "prestige or seniority. Return only valid JSON: "
    '{"jobs": [{"i": <job index>, "fit": <0-100>, "reason": "<max 14 words>", '
    '"missing": ["skill", ...]}]}. Include one entry for every job index you were given.'
)

MAX_RESUME_CHARS = 1600
MAX_JOB_CHARS = 520


def _job_block(index: int, job: dict) -> str:
    description = " ".join((job.get("description") or "").split())[:MAX_JOB_CHARS]
    return (
        f"[{index}] {job.get('title', '')} | {job.get('company', '')} | "
        f"{job.get('location', '')} | level: {job.get('seniority') or 'unspecified'}\n"
        f"{description}"
    )


async def rerank_jobs(
    resume_text: str, resume_skills: list[str], jobs: list[dict], limit: int = 20
) -> tuple[dict[int, dict[str, Any]], dict[str, Any]]:
    """Return ({job_index: {fit, reason, missing}}, llm_meta)."""
    subset = jobs[:limit]
    if not subset:
        return {}, fallback_meta("nothing_to_rerank")

    prompt = (
        "RESUME (truncated):\n"
        + " ".join((resume_text or "").split())[:MAX_RESUME_CHARS]
        + "\n\nRESUME SKILLS: "
        + ", ".join(str(skill) for skill in resume_skills)
        + "\n\nJOBS:\n"
        + "\n\n".join(_job_block(index, job) for index, job in enumerate(subset))
    )
    data, meta = await complete_json(RERANK_SYSTEM, prompt, max_tokens=1200)
    if not data:
        return {}, meta

    entries = data.get("jobs")
    if not isinstance(entries, list):
        return {}, {**meta, "used": False, "error": "bad_shape"}

    mapping: dict[int, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            index = int(entry.get("i"))
            fit = int(entry.get("fit"))
        except (TypeError, ValueError):
            continue
        if not 0 <= index < len(subset):
            continue
        fit = max(0, min(100, fit))
        reason = str(entry.get("reason") or "").strip()[:160]
        missing_raw = entry.get("missing")
        missing: list[str] = []
        if isinstance(missing_raw, list):
            missing = [str(item).strip().lower() for item in missing_raw if str(item).strip()][:4]
        mapping[index] = {"fit": fit, "reason": reason, "missing": missing}

    if not mapping:
        return {}, {**meta, "used": False, "error": "no_valid_scores"}
    return mapping, meta

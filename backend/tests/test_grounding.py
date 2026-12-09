"""Tests for the tailored resume draft and the grounding guards behind it."""

import asyncio

from app import agents
from app.agents import orchestrator
from app.config import settings
from app.grounding import traceable_resume
from app.tools import deterministic_document, merge_deterministic_summary, tailored_resume

RESUME = """Aarav Sharma
Bengaluru, India
aarav.sharma@example.com

Summary
Final-year Computer Science student at B.Tech, National Institute of Technology, Surathkal.
Built full-stack web projects with React, TypeScript and Python.

Education
B.Tech, Computer Science and Engineering, National Institute of Technology, Surathkal, 2021-2026.

Skills
Python, JavaScript, TypeScript, React, Node.js, SQL, PostgreSQL, Git, Docker, Figma, REST APIs, Machine Learning

Projects
Placement Prep Dashboard - React and TypeScript web app that ranks student resumes against job listings.
REST API for a notes service - Python, FastAPI, PostgreSQL, Docker.

Experience
Software Development Intern, Halcyon Labs, Bengaluru - built internal React dashboards.
"""

JOB = {
    "title": "Backend Engineer Intern",
    "company": "Northwind",
    "location": "Remote",
    "skills": ["python", "sql", "postgresql", "docker", "rest apis", "fastapi"],
}


def test_tailored_resume_names_the_role_and_the_shared_skills():
    draft = tailored_resume(RESUME, JOB)
    assert "Targeting Backend Engineer Intern" in draft
    # The candidate's own spelling wins over the posting's lowercased label.
    assert "Python, SQL, PostgreSQL, Docker, REST APIs, FastAPI" in draft


def test_tailored_resume_puts_the_relevant_work_first():
    draft = tailored_resume(RESUME, JOB)
    # The sections read in the order a recruiter reads them.
    assert draft.index("Summary") < draft.index("Skills")
    assert draft.index("Skills") < draft.index("Experience")
    assert draft.index("Experience") < draft.index("Projects")
    assert draft.index("Projects") < draft.index("Education")
    # The job's skills lead the skills list.
    assert draft.index("Python, SQL, PostgreSQL") < draft.index("JavaScript")
    # The one project that matches the posting survives, the other does not.
    assert "REST API for a notes service" in draft
    assert "Placement Prep Dashboard" not in draft


def test_tailored_resume_drops_work_with_nothing_to_do_with_the_posting():
    draft = tailored_resume(RESUME, JOB)
    assert "REST API for a notes service" in draft
    assert "Placement Prep Dashboard" not in draft


def test_tailored_resume_never_invents_a_skill():
    job = dict(JOB, skills=["python", "kubernetes"])
    draft = tailored_resume(RESUME, job)
    assert "kubernetes" not in draft.lower()
    assert "Kubernetes" not in draft


def test_tailored_resume_is_deterministic():
    assert tailored_resume(RESUME, JOB) == tailored_resume(RESUME, JOB)


def test_tailored_resume_survives_a_resume_without_headings():
    draft = tailored_resume("Aarav Sharma\nBuilt a Flask API with Python.", JOB)
    assert "Aarav Sharma" in draft
    assert "Built a Flask API with Python." in draft


def test_deterministic_document_returns_a_tailored_resume_not_the_raw_text():
    draft, cover = deterministic_document(RESUME, JOB)
    assert draft != RESUME
    assert "Targeting Backend Engineer Intern" in draft
    assert "Northwind" in cover


def test_deterministic_document_does_not_invent_skills():
    draft, cover = deterministic_document(RESUME, dict(JOB, skills=["kubernetes"]))
    assert "kubernetes" not in cover.lower()
    assert "kubernetes" not in draft.lower()


def test_traceable_resume_drops_lines_the_source_cannot_support():
    source = "Aarav Sharma\nSkills: Python, SQL\nBuilt a Flask API with Python and SQL."
    candidate = (
        "Aarav Sharma\n"
        "Summary\n"
        "Improved response times by 40%.\n"
        "Built a Flask API with Python and SQL.\n"
        "Experience\n"
        "Software Engineer at Globex"
    )
    result = traceable_resume(candidate, source, {"title": "Backend Engineer"})
    assert result is not None
    assert "40%" not in result
    assert "Globex" not in result
    assert "Built a Flask API with Python and SQL." in result


def test_traceable_resume_allows_the_role_it_is_writing_for():
    source = "Aarav Sharma\nSkills: Python\nBuilt a Flask API with Python."
    candidate = "Aarav Sharma\nSkills\nPython\nBackend Engineer Intern"
    result = traceable_resume(candidate, source, {"title": "Backend Engineer Intern"})
    assert result is not None
    assert "Backend Engineer Intern" in result


def test_traceable_resume_restores_the_contact_header():
    source = "Aarav Sharma\nBengaluru, India\naarav.sharma@example.com\nSkills: Python\nBuilt a Flask API with Python."
    candidate = "Skills\nPython\nBuilt a Flask API with Python.\n"
    result = traceable_resume(candidate, source, {"title": "Backend Engineer"})
    assert result is not None
    assert result.startswith("Aarav Sharma")
    assert "aarav.sharma@example.com" in result


def test_traceable_resume_rejects_a_rewrite_that_drops_the_job_skills():
    source = "Aarav Sharma\nSkills: Python, SQL, Flask\nBuilt a Flask API with Python and SQL."
    candidate = "Aarav Sharma\nSummary\nBuilt a React dashboard for a college club."
    job = {"title": "Backend Engineer", "skills": ["python", "sql"]}
    assert traceable_resume(candidate, source, job) is None


def test_traceable_resume_rejects_a_rewrite_that_is_too_short_to_be_the_resume():
    source = "Aarav Sharma\nSkills: Python\n" + ("Built a Flask API with Python. " * 20)
    candidate = "Aarav Sharma\nSkills: Python"
    assert traceable_resume(candidate, source, {"title": "Backend Engineer"}) is None


def test_traceable_resume_keeps_a_summary_that_uses_an_ordinary_word():
    source = (
        "Aarav Sharma\n"
        "Summary\n"
        "Final-year Computer Science student.\n"
        "Skills\n"
        "JavaScript, TypeScript, React"
    )
    candidate = (
        "Aarav Sharma\n"
        "Summary\n"
        "Final-year Computer Science student. Skilled in JavaScript, TypeScript, and React.\n"
        "Skills\n"
        "JavaScript, TypeScript, React"
    )
    result = traceable_resume(candidate, source, {"title": "Web Developer"})
    assert result is not None
    assert "Skilled in JavaScript" in result


def test_traceable_resume_still_rejects_a_made_up_employer():
    source = "Aarav Sharma\nSkills: Python\nBuilt a Flask API with Python."
    candidate = "Aarav Sharma\nSkills\nPython\nSoftware Engineer at Globex"
    result = traceable_resume(candidate, source, {"title": "Backend Engineer"})
    assert result is not None
    assert "Globex" not in result


def test_traceable_resume_still_rejects_a_made_up_organisation_name():
    source = "Aarav Sharma\nSkills: Python\nBuilt a Flask API with Python."
    candidate = "Aarav Sharma\nSkills\nPython\nGraduated from Stanford University"
    result = traceable_resume(candidate, source, {"title": "Backend Engineer"})
    assert result is not None
    assert "Stanford" not in result
    assert "University" not in result


def test_traceable_resume_drops_a_heading_with_nothing_under_it():
    source = "Aarav Sharma\nSkills: Python\nBuilt a Flask API with Python."
    candidate = "Aarav Sharma\nSummary\n\nSkills\nPython"
    result = traceable_resume(candidate, source, {"title": "Backend Engineer"})
    assert result is not None
    assert "Summary" not in result
    assert "Skills" in result


def test_merge_deterministic_summary_fills_in_a_dropped_summary():
    fallback = tailored_resume(RESUME, JOB)
    grounded = "Aarav Sharma\nBengaluru, India\n\nExperience\nBuilt internal React dashboards."
    merged = merge_deterministic_summary(grounded, fallback)
    assert "Targeting Backend Engineer Intern" in merged
    assert merged.index("Summary") < merged.index("Experience")


def test_merge_deterministic_summary_keeps_the_summary_the_model_wrote():
    fallback = tailored_resume(RESUME, JOB)
    grounded = "Aarav Sharma\nBengaluru, India\n\nSummary\nSkilled in Python.\n\nExperience\nBuilt internal React dashboards."
    merged = merge_deterministic_summary(grounded, fallback)
    assert "Skilled in Python." in merged
    assert "Targeting Backend Engineer Intern" not in merged


def _fake_llm(payload: dict):
    async def complete_json(system, prompt, **kwargs):
        return payload, {
            "provider": "test",
            "model": "test/model",
            "used": True,
            "latency_ms": 1,
            "error": None,
        }

    return complete_json


def _enable_llm(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")


def test_draft_agent_returns_the_tailored_resume_the_model_wrote(monkeypatch):
    _enable_llm(monkeypatch)
    payload = {
        "cover_note": (
            "Dear Hiring Team,\n\n"
            "I am applying for the Backend Engineer Intern role at Northwind. "
            "I built a Flask API with Python and SQL.\n\n"
            "Sincerely,\nAarav Sharma"
        ),
        "resume_draft": (
            "Aarav Sharma\n"
            "Bengaluru, India\n"
            "aarav.sharma@example.com\n"
            "\n"
            "Skills\n"
            "Python, SQL, PostgreSQL, Docker, REST APIs, FastAPI, React, Figma\n"
            "\n"
            "Experience\n"
            "Software Development Intern, Halcyon Labs, Bengaluru\n"
            "Built internal React dashboards using Python and SQL.\n"
            "\n"
            "Projects\n"
            "REST API for a notes service - Python, FastAPI, PostgreSQL, Docker.\n"
            "\n"
            "Education\n"
            "B.Tech, Computer Science and Engineering, National Institute of Technology, Surathkal, 2021-2026.\n"
        ),
    }
    monkeypatch.setattr(agents, "complete_json", _fake_llm(payload))

    resume, cover, meta = asyncio.run(orchestrator.docs.draft(RESUME, JOB))

    assert meta["used"] is True
    assert meta["resume"]["used"] is True
    assert meta["cover"]["used"] is True
    assert "Aarav Sharma" in resume
    assert "REST API for a notes service" in resume
    assert "Placement Prep Dashboard" not in resume
    assert cover.startswith("Dear Hiring Team,")


def test_draft_agent_falls_back_when_the_resume_cannot_be_grounded(monkeypatch):
    _enable_llm(monkeypatch)
    payload = {
        "cover_note": (
            "Dear Hiring Team,\n\n"
            "I am applying for the Backend Engineer Intern role at Northwind. "
            "I built a Flask API with Python and SQL.\n\n"
            "Sincerely,\nAarav Sharma"
        ),
        "resume_draft": (
            "Aarav Sharma\n"
            "Summary\n"
            "Led a team of engineers and shipped a Kubernetes platform.\n"
            "Experience\n"
            "Software Engineer at Globex"
        ),
    }
    monkeypatch.setattr(agents, "complete_json", _fake_llm(payload))

    resume, cover, meta = asyncio.run(orchestrator.docs.draft(RESUME, JOB))

    assert meta["resume"]["used"] is False
    assert "Globex" not in resume
    assert "Kubernetes" not in resume
    # The deterministic draft is still a tailored one.
    assert "Targeting Backend Engineer Intern" in resume
    assert cover.startswith("Dear Hiring Team,")


def test_draft_agent_fills_in_the_summary_when_the_model_drops_it(monkeypatch):
    _enable_llm(monkeypatch)
    payload = {
        "cover_note": (
            "Dear Hiring Team,\n\n"
            "I am applying for the Backend Engineer Intern role at Northwind. "
            "I built a Flask API with Python and SQL.\n\n"
            "Sincerely,\nAarav Sharma"
        ),
        "resume_draft": (
            "Aarav Sharma\n"
            "Bengaluru, India\n"
            "aarav.sharma@example.com\n"
            "\n"
            "Summary\n"
            "Worked at Globex for many years.\n"
            "\n"
            "Experience\n"
            "Software Development Intern, Halcyon Labs, Bengaluru\n"
            "Built internal React dashboards using Python and SQL.\n"
            "\n"
            "Skills\n"
            "Python, SQL, PostgreSQL, Docker, REST APIs, FastAPI, React, Figma\n"
            "\n"
            "Education\n"
            "B.Tech, Computer Science and Engineering, National Institute of Technology, Surathkal, 2021-2026.\n"
        ),
    }
    monkeypatch.setattr(agents, "complete_json", _fake_llm(payload))

    resume, cover, meta = asyncio.run(orchestrator.docs.draft(RESUME, JOB))

    assert meta["resume"]["used"] is True
    assert "Globex" not in resume
    # The summary the model could not ground is replaced by one that can.
    assert "Targeting Backend Engineer Intern" in resume
    assert resume.index("Summary") < resume.index("Experience")


def test_draft_agent_falls_back_when_the_model_returns_nothing(monkeypatch):
    _enable_llm(monkeypatch)

    async def complete_json(system, prompt, **kwargs):
        return None, {
            "provider": "test",
            "model": "test/model",
            "used": False,
            "latency_ms": 1,
            "error": "rate_limited",
        }

    monkeypatch.setattr(agents, "complete_json", complete_json)

    resume, cover, meta = asyncio.run(orchestrator.docs.draft(RESUME, JOB))

    assert meta["used"] is False
    assert "Targeting Backend Engineer Intern" in resume
    assert cover.startswith("Dear Hiring Team,")

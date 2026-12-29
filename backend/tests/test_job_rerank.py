import asyncio
from datetime import datetime, timedelta, timezone

from app.job_intent import apply_llm_fit
from app.job_rerank import rerank_jobs
from app.services.jobs import sort_jobs

NOW = datetime.now(timezone.utc)


def _job(**overrides):
    job = {
        "id": 1,
        "title": "Security Researcher - Intern",
        "company": "Acme",
        "location": "Bengaluru, India",
        "description": "Threat hunting with Python and Linux.",
        "match_score": 60,
        "posted_at": NOW - timedelta(days=2),
        "pay_monthly_inr": None,
    }
    job.update(overrides)
    return job


def test_rerank_scores_are_parsed_and_validated(monkeypatch):
    async def fake_complete_json(system, prompt, *, max_tokens=None):
        return (
            {
                "jobs": [
                    {"i": 0, "fit": 82, "reason": "Strong SOC and Python fit.", "missing": ["Splunk"]},
                    {"i": 1, "fit": 120, "reason": "Clamped.", "missing": "not-a-list"},
                    {"i": 9, "fit": 50, "reason": "Out of range index."},
                    {"i": "x", "fit": 40},
                ]
            },
            {"used": True},
        )

    monkeypatch.setattr("app.job_rerank.complete_json", fake_complete_json)
    jobs = [_job(), _job(company="Beta")]
    mapping, meta = asyncio.run(rerank_jobs("resume text", ["python"], jobs))
    assert meta["used"] is True
    assert set(mapping) == {0, 1}
    assert mapping[0] == {"fit": 82, "reason": "Strong SOC and Python fit.", "missing": ["splunk"]}
    assert mapping[1]["fit"] == 100
    assert mapping[1]["missing"] == []


def test_rerank_fails_open_when_the_model_returns_nothing(monkeypatch):
    async def fake_complete_json(system, prompt, *, max_tokens=None):
        return None, {"used": False, "error": "timeout"}

    monkeypatch.setattr("app.job_rerank.complete_json", fake_complete_json)
    mapping, meta = asyncio.run(rerank_jobs("resume", ["python"], [_job()]))
    assert mapping == {}
    assert meta["used"] is False


def test_apply_llm_fit_blends_and_keeps_evidence():
    job = _job(match_score=60)
    apply_llm_fit(job, 90, "Direct SOC match", ["Splunk"])
    # 0.65 * 90 + 0.35 * 60 = 79.5 -> 80
    assert job["match_score"] == 80
    assert job["fit_source"] == "ai"
    assert job["fit_reason"] == "Direct SOC match"
    assert job["missing_skills"] == ["splunk"]


def test_sort_newest_puts_recent_first():
    old = _job(id=1, company="Old", posted_at=NOW - timedelta(days=20), match_score=90)
    new = _job(id=2, company="New", posted_at=NOW - timedelta(days=1), match_score=50)
    ordered = sort_jobs([old, new], "newest", "security internship", "")
    assert [job["company"] for job in ordered] == ["New", "Old"]


def test_sort_pay_puts_disclosed_inr_first_and_unknown_last():
    a = _job(id=1, company="Unknown", pay_monthly_inr=None)
    b = _job(id=2, company="Low", pay_monthly_inr=15000)
    c = _job(id=3, company="High", pay_monthly_inr=40000)
    ordered = sort_jobs([a, b, c], "pay", "security internship", "")
    assert [job["company"] for job in ordered] == ["High", "Low", "Unknown"]


def test_sort_near_prefers_same_city_then_remote_then_other_india():
    mumbai = _job(id=1, company="Mumbai", location="Mumbai, India", match_score=40)
    bengaluru = _job(id=2, company="Bengaluru", location="Bengaluru, India", match_score=90)
    remote = _job(id=3, company="Remote", location="Remote", match_score=70)
    ordered = sort_jobs([bengaluru, remote, mumbai], "near", "security internship", "Mumbai")
    assert [job["company"] for job in ordered] == ["Mumbai", "Remote", "Bengaluru"]

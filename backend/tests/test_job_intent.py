from datetime import datetime, timedelta, timezone

from app.job_intent import (
    dedupe_jobs,
    detect_level,
    level_label,
    min_years,
    parse_intent,
    rank_with_report,
)

NOW = datetime.now(timezone.utc)


def _job(**overrides):
    job = {
        "title": "Cybersecurity Intern",
        "company": "Acme",
        "location": "Mumbai, India",
        "url": "https://example.com/1",
        "skills": ["python"],
        "description": "Assist the security team with threat detection and SIEM triage.",
        "posted_at": NOW - timedelta(days=2),
        "source": "greenhouse",
        "seniority": "",
        "employment_type": "",
    }
    job.update(overrides)
    return job


def test_parse_intent_splits_role_from_level():
    intern = parse_intent("cybersecurity internship", "Mumbai")
    assert intern.seniority == "intern"
    assert intern.explicit_seniority is True
    assert intern.role_terms == ("cybersecurity",)
    assert intern.location_kind == "city"
    assert intern.city == "mumbai"

    entry = parse_intent("python developer", "")
    assert entry.seniority == "entry"
    assert entry.explicit_seniority is False
    assert entry.role_terms == ("python", "developer")

    senior = parse_intent("senior data engineer", "remote")
    assert senior.seniority == "senior"
    assert senior.location_kind == "remote"
    assert "senior" not in senior.role_terms


def test_detect_level_reads_the_title():
    assert detect_level("Cybersecurity Intern") == "intern"
    assert detect_level("Senior Security Engineer") == "senior"
    assert detect_level("Sr. Security Engineer (Penetration Testing)") == "senior"
    assert detect_level("Director of Product") == "exec"
    assert detect_level("Associate Director - Delivery") == "exec"
    assert detect_level("Staff Software Engineer") == "lead"
    assert detect_level("Junior Software Engineer") == "entry"
    assert detect_level("Software Engineer") == "unspecified"
    assert detect_level("Product Role", employment_type="Intern") == "intern"


def test_min_years_reads_requirements():
    assert min_years("Requirements: 3+ years of experience") == 3
    assert min_years("0-2 years of experience") == 0
    assert min_years("No experience needed") is None


def test_intern_query_drops_senior_and_director_roles():
    jobs = [
        _job(title="Chief Information Security Officer", company="BigCo"),
        _job(title="Senior Security Engineer", company="BigCo"),
        _job(title="Cybersecurity Intern", company="SecureCo"),
        _job(title="Product Management Intern", company="SecureCo", description="Security company interns"),
    ]
    report = rank_with_report(jobs, ["python", "linux"], "cybersecurity internship", "Mumbai")
    titles = [job["title"] for job in report.jobs]
    assert "Cybersecurity Intern" in titles
    assert "Chief Information Security Officer" not in titles
    assert "Senior Security Engineer" not in titles
    assert report.hidden["seniority"] >= 2


def test_intern_query_does_not_accept_a_senior_role_that_mentions_internships():
    job = _job(
        title="Staff Software Engineer, Data Infrastructure",
        description="You will mentor interns in our internship program.",
    )
    report = rank_with_report([job], ["python"], "cybersecurity internship", "Mumbai")
    assert report.jobs == []


def test_default_query_hides_senior_roles_for_students():
    jobs = [
        _job(title="Senior Data Analyst", company="A"),
        _job(title="Data Analyst", company="B", description="Analyse data with SQL and Python."),
    ]
    report = rank_with_report(jobs, ["sql"], "data analyst", "")
    assert [job["company"] for job in report.jobs] == ["B"]
    assert report.hidden["seniority"] == 1


def test_explicit_senior_query_allows_senior_roles():
    jobs = [
        _job(title="Senior Python Developer", company="A", description="Python services."),
        _job(title="Python Intern", company="B"),
    ]
    report = rank_with_report(jobs, ["python"], "senior python developer", "")
    assert [job["company"] for job in report.jobs] == ["A"]


def test_location_mumbai_keeps_india_and_hides_foreign_onsite():
    jobs = [
        _job(title="Security Intern", company="MumbaiCo", location="Mumbai, India"),
        _job(title="Security Intern", company="IndiaCo", location="Bengaluru, Karnataka, India"),
        _job(title="Security Intern", company="UsCo", location="Austin, TX"),
        _job(title="Security Intern", company="RemoteUs", location="Remote - USA"),
        _job(title="Security Intern", company="WorldCo", location="Remote"),
    ]
    report = rank_with_report(jobs, [], "security internship", "Mumbai")
    companies = {job["company"] for job in report.jobs}
    assert companies == {"MumbaiCo", "IndiaCo", "WorldCo"}
    assert report.hidden["location"] == 2
    # Mumbai ranks above other-India, which ranks above worldwide remote.
    assert report.jobs[0]["company"] == "MumbaiCo"


def test_remote_location_hides_onsite_roles():
    jobs = [
        _job(title="Security Intern", company="Onsite", location="Mumbai, India"),
        _job(title="Security Intern", company="Remote", location="Remote"),
    ]
    report = rank_with_report(jobs, [], "security internship", "remote")
    assert [job["company"] for job in report.jobs] == ["Remote"]
    assert report.hidden["location"] == 1


def test_stale_listings_are_hidden():
    jobs = [
        _job(company="Old", posted_at=NOW - timedelta(days=70)),
        _job(company="New", posted_at=NOW - timedelta(days=1)),
    ]
    report = rank_with_report(jobs, [], "cybersecurity internship", "")
    assert [job["company"] for job in report.jobs] == ["New"]
    assert report.hidden["stale"] == 1


def test_off_role_listings_are_hidden():
    jobs = [
        _job(title="Marketing Intern", company="SalesCo", description="Sell our security platform."),
        _job(title="Cybersecurity Intern", company="SecCo"),
    ]
    report = rank_with_report(jobs, [], "cybersecurity internship", "")
    assert [job["company"] for job in report.jobs] == ["SecCo"]
    assert report.hidden["role"] == 1


def test_skills_and_reasons_are_explained():
    report = rank_with_report([_job(skills=["python", "linux"])], ["python", "linux", "sql"], "cybersecurity internship", "Mumbai")
    job = report.jobs[0]
    assert job["match_score"] > 50
    assert any("Skills 2/2" in reason for reason in job["reasons"])
    assert any("Internship" in reason for reason in job["reasons"])
    assert job["seniority"] == "Internship"
    assert job["fit_source"] == "template"
    assert job["matched_skills"] == ["linux", "python"]
    assert job["missing_skills"] == []
    assert job["fit_reason"].startswith("Skill overlap 2/2")


def test_skill_coverage_prefers_the_role_the_resume_covers():
    lean = _job(company="Lean", title="Cybersecurity Intern", skills=["python", "linux"])
    broad = _job(
        company="Broad",
        title="Cybersecurity Intern",
        skills=["python", "linux", "java", "go", "rust", "aws", "azure", "docker"],
    )
    report = rank_with_report([broad, lean], ["python", "linux"], "cybersecurity internship", "")
    assert [job["company"] for job in report.jobs] == ["Lean", "Broad"]
    assert report.jobs[0]["fit_reason"].startswith("Skill overlap 2/2")
    assert len(report.jobs[1]["missing_skills"]) == 4


def test_pay_from_the_description_is_exposed():
    job = _job(
        title="Cybersecurity Intern",
        description="Stipend: ₹25,000 per month. Threat triage with Python.",
        skills=["python"],
    )
    report = rank_with_report([job], ["python"], "cybersecurity internship", "")
    assert report.jobs[0]["pay_monthly_inr"] == 25000
    assert "25,000" in report.jobs[0]["pay_label"]


def test_dedupe_prefers_the_employer_direct_listing():
    aggregator = _job(source="adzuna", company="Acme Corp", title="Security Intern", url="https://adzuna/1")
    employer = _job(source="greenhouse", company="Acme Corp", title="Security Intern", url="https://acme/1")
    kept = dedupe_jobs([aggregator, employer])
    assert len(kept) == 1
    assert kept[0]["source"] == "greenhouse"
    assert kept[0]["url"] == "https://acme/1"


def test_level_labels():
    assert level_label("intern") == "Internship"
    assert level_label("unspecified") == ""

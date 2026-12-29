def _upload(client, headers, sample_pdf):
    response = client.post(
        "/api/resume/upload",
        headers=headers,
        files={"file": ("resume.pdf", sample_pdf, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_search_reports_hidden_counts_and_reasons(client, headers, sample_pdf):
    _upload(client, headers, sample_pdf)

    response = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "location": "Mumbai"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["source"] == "fixtures"
    assert payload["cached"] is False
    assert payload["scanned"] >= len(payload["jobs"])
    assert payload["sources_checked"] == ["fixtures"]
    assert payload["sources_failed"] == []
    assert payload["hidden"].get("role", 0) >= 1

    job = payload["jobs"][0]
    assert "Intern" in job["title"]
    assert job["seniority"] == "Internship"
    assert job["reasons"]
    assert job["snippet"]
    assert job["posted_at"]

    again = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "location": "Mumbai"},
    )
    assert again.json()["cached"] is True
    assert again.json()["jobs"][0]["id"] == job["id"]


def test_all_sources_down_returns_an_honest_503(client, headers, sample_pdf, monkeypatch):
    _upload(client, headers, sample_pdf)
    from app.sources import CollectedJobs

    async def fake_collect(intent, provider):
        return CollectedJobs(jobs=[], checked=set(), failed={"greenhouse", "lever", "jobicy"})

    monkeypatch.setattr("app.services.jobs.collect_jobs", fake_collect)
    response = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "python developer"},
    )
    assert response.status_code == 503
    payload = response.json()
    assert payload["error"]["code"] == "jobs_unavailable"
    assert payload["request_id"]


def test_partial_outage_with_no_matches_is_an_empty_list(client, headers, sample_pdf, monkeypatch):
    _upload(client, headers, sample_pdf)
    from app.sources import CollectedJobs

    async def fake_collect(intent, provider):
        return CollectedJobs(jobs=[], checked={"greenhouse"}, failed={"lever"})

    monkeypatch.setattr("app.services.jobs.collect_jobs", fake_collect)
    response = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "python developer"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["jobs"] == []
    assert payload["sources_checked"] == ["greenhouse"]
    assert payload["sources_failed"] == ["lever"]


def test_search_supports_sort_modes_and_fit_evidence(client, headers, sample_pdf):
    _upload(client, headers, sample_pdf)

    response = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "location": "Mumbai"},
    )
    payload = response.json()
    assert payload["sort"] == "fit"
    job = payload["jobs"][0]
    assert job["fit_source"] == "template"
    assert job["fit_reason"].startswith("Skill overlap")
    assert "missing_skills" in job
    assert "pay_monthly_inr" in job

    by_pay = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "location": "Mumbai", "sort": "pay"},
    )
    assert by_pay.status_code == 200
    assert by_pay.json()["sort"] == "pay"

    newest = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "location": "Mumbai", "sort": "newest"},
    )
    assert newest.status_code == 200
    assert newest.json()["sort"] == "newest"

    bad = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship", "sort": "best-company"},
    )
    assert bad.status_code == 422

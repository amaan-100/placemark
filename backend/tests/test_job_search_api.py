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

    assert payload["source"] == "mock_fallback"
    assert payload["cached"] is False
    assert payload["scanned"] >= len(payload["jobs"])
    assert payload["sources_checked"] == ["mock_fallback"]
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

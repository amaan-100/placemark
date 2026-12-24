import uuid

from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditEvent


def _upload(client, headers, sample_pdf):
    response = client.post(
        "/api/resume/upload",
        headers=headers,
        files={"file": ("resume.pdf", sample_pdf, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_draft(client, headers, sample_pdf):
    _upload(client, headers, sample_pdf)
    search = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship"},
    )
    assert search.status_code == 200, search.text
    job = search.json()["jobs"][0]
    draft = client.post(
        "/api/applications/draft",
        headers=headers,
        json={"job_id": job["id"]},
    )
    assert draft.status_code == 201, draft.text
    return draft.json()


def test_health_and_session_headers(client, headers):
    response = client.get("/api/health", headers=headers)
    assert response.status_code == 200
    assert response.json()["approval_gate"] is True
    assert response.headers["X-Session-Id"] == headers["X-Session-Id"]
    assert response.headers.get("X-Request-ID")


def test_happy_path_upload_search_draft_approve(client, headers, sample_pdf):
    uploaded = _upload(client, headers, sample_pdf)
    assert uploaded["resume_id"] > 0
    assert "python" in uploaded["facts"]["skills"]
    assert "raw_text" not in uploaded["facts"]

    latest = client.get("/api/resume/latest", headers=headers)
    assert latest.status_code == 200
    assert latest.json()["id"] == uploaded["resume_id"]

    search = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship"},
    )
    assert search.status_code == 200, search.text
    payload = search.json()
    assert payload["source"] == "mock_fallback"
    assert payload["cached"] is False
    assert payload["jobs"]
    job = payload["jobs"][0]
    assert job["id"] > 0
    assert job["match_score"] >= 0

    cached = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "cybersecurity internship"},
    )
    assert cached.status_code == 200
    assert cached.json()["cached"] is True
    assert cached.json()["jobs"][0]["id"] == job["id"]

    draft = client.post(
        "/api/applications/draft",
        headers=headers,
        json={"job_id": job["id"]},
    )
    assert draft.status_code == 201, draft.text
    drafted = draft.json()
    assert drafted["status"] == "PENDING_APPROVAL"
    assert drafted["cover_note"]
    assert drafted["resume_draft"]

    application_id = drafted["application_id"]
    approve = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["status"] == "APPROVED"

    repeated = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "APPROVED"
    assert "already" in repeated.json()["message"].lower()

    applications = client.get("/api/applications", headers=headers)
    assert applications.status_code == 200
    assert len(applications.json()["applications"]) == 1
    assert applications.json()["applications"][0]["status"] == "APPROVED"

    dashboard = client.get("/api/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json() == {
        "applications": 1,
        "pending_approvals": 0,
        "interviews": 0,
        "approved": 1,
        "applied": 0,
    }

    traces = client.get("/api/traces", headers=headers)
    assert traces.status_code == 200
    trace_agents = {trace["agent"] for trace in traces.json()}
    assert {"resume", "job", "document"}.issubset(trace_agents)
    for trace in traces.json():
        llm = trace["output"].get("llm")
        if llm is not None:
            assert set(llm) == {"used"}


def test_llm_status_hides_provider_details(client, headers):
    response = client.get("/api/llm/status", headers=headers)
    assert response.status_code == 200
    assert set(response.json()) == {"enabled", "available"}


def test_interview_flow(client, headers):
    started = client.post(
        "/api/interviews",
        headers=headers,
        json={"goal": "cybersecurity internship"},
    )
    assert started.status_code == 201, started.text
    body = started.json()
    interview_id = body["interview_id"]
    assert body["question"]
    assert body["turn"] == 0
    assert body["max_turns"] == 3
    assert body["status"] == "IN_PROGRESS"

    answer = (
        "I would first contain the incident because evidence can be lost quickly. "
        "For example, I would isolate the host, capture logs, test my hypothesis, "
        "monitor for lateral movement, and document risk before we mitigate."
    )
    turns = 0
    status = "IN_PROGRESS"
    while status != "COMPLETE" and turns < 5:
        turns += 1
        evaluated = client.post(
            f"/api/interviews/{interview_id}/evaluate",
            headers=headers,
            json={"interview_id": interview_id, "answer": answer},
        )
        assert evaluated.status_code == 200, evaluated.text
        body = evaluated.json()
        assert body["turn"] == turns
        assert body["max_turns"] == 3
        assert 0 <= body["score"] <= 100
        assert body["feedback"]
        assert set(body["rubric"]) == {"relevance", "structure", "evidence", "accuracy"}
        status = body["status"]
    assert status == "COMPLETE"
    assert turns == 3

    detail = client.get(f"/api/interviews/{interview_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["status"] == "COMPLETE"
    assert detail_body["turn_count"] == 3
    assert len(detail_body["turns"]) == 3
    assert all(turn["answer"] == answer for turn in detail_body["turns"])
    assert detail_body["weak_areas"]


def test_sessions_are_isolated(client, sample_pdf):
    first = {"X-Session-Id": str(uuid.uuid4())}
    second = {"X-Session-Id": str(uuid.uuid4())}

    _upload(client, first, sample_pdf)
    assert client.get("/api/resume/latest", headers=first).status_code == 200
    assert client.get("/api/resume/latest", headers=second).status_code == 404
    assert client.get("/api/dashboard", headers=second).json()["applications"] == 0


def test_rejects_non_pdf_and_bad_magic(client, headers):
    wrong_type = client.post(
        "/api/resume/upload",
        headers=headers,
        files={"file": ("resume.txt", b"hello", "text/plain")},
    )
    assert wrong_type.status_code == 400
    assert wrong_type.json()["error"]["code"] == "invalid_file_type"

    bad_magic = client.post(
        "/api/resume/upload",
        headers=headers,
        files={"file": ("resume.pdf", b"not a pdf", "application/pdf")},
    )
    assert bad_magic.status_code == 422
    assert bad_magic.json()["error"]["code"] == "invalid_pdf"


def test_validation_and_unknown_job_errors(client, headers, sample_pdf):
    invalid = client.post(
        "/api/jobs/search",
        headers=headers,
        json={"query": "x"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    _upload(client, headers, sample_pdf)
    missing_job = client.post(
        "/api/applications/draft",
        headers=headers,
        json={"job_id": 999999},
    )
    assert missing_job.status_code == 404
    assert missing_job.json()["error"]["code"] == "job_not_found"


def test_draft_can_be_edited_before_and_after_approval(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={
            "cover_note": "Edited cover note for the role.",
            "resume_draft": "Edited resume summary with Python and SQL.",
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["cover_note"] == "Edited cover note for the role."
    assert edited.json()["resume_draft"] == "Edited resume summary with Python and SQL."
    assert edited.json()["status"] == "PENDING_APPROVAL"

    partial = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"cover_note": "A shorter edited cover note."},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["cover_note"] == "A shorter edited cover note."
    assert partial.json()["resume_draft"] == "Edited resume summary with Python and SQL."

    approved = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    no_change = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={
            "cover_note": "A shorter edited cover note.",
            "resume_draft": "Edited resume summary with Python and SQL.",
        },
    )
    assert no_change.status_code == 200, no_change.text
    assert no_change.json()["status"] == "APPROVED"

    reopened = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"cover_note": "Approved text changed after review."},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "PENDING_APPROVAL"
    assert reopened.json()["cover_note"] == "Approved text changed after review."

    reapproved = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert reapproved.status_code == 200, reapproved.text
    assert reapproved.json()["status"] == "APPROVED"


def test_draft_edit_validation_and_access(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    empty = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"cover_note": "   "},
    )
    assert empty.status_code == 422

    missing = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={},
    )
    assert missing.status_code == 422

    unknown = client.patch(
        "/api/applications/999999",
        headers=headers,
        json={"cover_note": "Nope."},
    )
    assert unknown.status_code == 404

    other_session = {"X-Session-Id": str(uuid.uuid4())}
    isolated = client.patch(
        f"/api/applications/{application_id}",
        headers=other_session,
        json={"cover_note": "Should not update."},
    )
    assert isolated.status_code == 404


def test_application_can_be_deleted(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    other_session = {"X-Session-Id": str(uuid.uuid4())}
    isolated = client.delete(f"/api/applications/{application_id}", headers=other_session)
    assert isolated.status_code == 404

    deleted = client.delete(f"/api/applications/{application_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 1

    remaining = client.get("/api/applications", headers=headers)
    assert remaining.status_code == 200
    assert remaining.json()["applications"] == []

    repeated = client.delete(f"/api/applications/{application_id}", headers=headers)
    assert repeated.status_code == 404

    dashboard = client.get("/api/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["applications"] == 0
    assert dashboard.json()["pending_approvals"] == 0
    assert dashboard.json()["approved"] == 0


def test_deadline_can_be_set_on_pending_application(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-11-15"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["deadline"] == "2026-11-15"
    assert edited.json()["status"] == "PENDING_APPROVAL"

    listed = client.get("/api/applications", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["applications"][0]["deadline"] == "2026-11-15"


def test_deadline_accepts_iso_datetime_and_normalizes(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-11-15T00:00:00Z"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["deadline"] == "2026-11-15"


def test_deadline_only_edit_keeps_approved_status(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    approved = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-12-01"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["deadline"] == "2026-12-01"
    assert edited.json()["status"] == "APPROVED"


def test_cover_note_edit_on_approved_resets_status(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    approved = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"cover_note": "Rewritten cover note after approval."},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["status"] == "PENDING_APPROVAL"
    assert edited.json()["cover_note"] == "Rewritten cover note after approval."


def test_invalid_deadline_is_rejected(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    invalid = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "not-a-date"},
    )
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["error"]["code"] == "validation_error"


def test_deadline_can_be_cleared_with_explicit_null(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    set_deadline = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-12-31"},
    )
    assert set_deadline.status_code == 200, set_deadline.text
    assert set_deadline.json()["deadline"] == "2026-12-31"

    cleared = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["deadline"] is None

    listed = client.get("/api/applications", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["applications"][0]["deadline"] is None


def test_deadline_only_patch_is_not_a_missing_field_error(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-10-01"},
    )
    assert edited.status_code == 200, edited.text
    assert "provide at least one" not in edited.text.lower()
    assert edited.json()["deadline"] == "2026-10-01"


def test_applied_status_requires_approval_and_is_idempotent(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    early = client.post(f"/api/applications/{application_id}/applied", headers=headers)
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "invalid_status_transition"

    approved = client.post(
        f"/api/applications/{application_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text

    applied = client.post(f"/api/applications/{application_id}/applied", headers=headers)
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "APPLIED"
    assert "never submits" in applied.json()["message"].lower()

    repeated = client.post(f"/api/applications/{application_id}/applied", headers=headers)
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "APPLIED"
    assert "already" in repeated.json()["message"].lower()

    listed = client.get("/api/applications", headers=headers).json()["applications"]
    assert listed[0]["status"] == "APPLIED"

    dashboard = client.get("/api/dashboard", headers=headers).json()
    assert dashboard["applied"] == 1
    assert dashboard["approved"] == 0
    assert dashboard["pending_approvals"] == 0

    other_session = {"X-Session-Id": str(uuid.uuid4())}
    isolated = client.post(
        f"/api/applications/{application_id}/applied",
        headers=other_session,
    )
    assert isolated.status_code == 404


def test_marking_applied_records_an_audit_event(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]
    client.post(f"/api/applications/{application_id}/approve", headers=headers)
    marked = client.post(f"/api/applications/{application_id}/applied", headers=headers)
    assert marked.status_code == 200, marked.text

    with SessionLocal() as db:
        events = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.application_id == application_id,
                    AuditEvent.action == "application_marked_applied",
                )
            )
        )
        assert len(events) == 1
        assert events[0].details == {"from": "APPROVED", "to": "APPLIED"}
        assert events[0].actor == "student"


def test_editing_an_applied_draft_resets_it_to_pending(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]
    client.post(f"/api/applications/{application_id}/approve", headers=headers)
    client.post(f"/api/applications/{application_id}/applied", headers=headers)

    deadline_only = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"deadline": "2026-12-15"},
    )
    assert deadline_only.status_code == 200, deadline_only.text
    assert deadline_only.json()["status"] == "APPLIED"
    assert deadline_only.json()["deadline"] == "2026-12-15"

    edited = client.patch(
        f"/api/applications/{application_id}",
        headers=headers,
        json={"cover_note": "Changed after the application was sent."},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["status"] == "PENDING_APPROVAL"
    assert edited.json()["cover_note"] == "Changed after the application was sent."

    approved_again = client.post(
        f"/api/applications/{application_id}/approve", headers=headers
    )
    assert approved_again.status_code == 200, approved_again.text
    assert approved_again.json()["status"] == "APPROVED"


def test_export_requires_approval_and_bundles_both_documents(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]

    early = client.get(f"/api/applications/{application_id}/export", headers=headers)
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "approval_required"

    approved = client.post(f"/api/applications/{application_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text

    exported = client.get(f"/api/applications/{application_id}/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("text/plain")
    assert "attachment" in exported.headers["content-disposition"]
    assert ".txt" in exported.headers["content-disposition"]
    assert exported.headers["cache-control"] == "no-store"
    body = exported.text
    assert "COVER NOTE" in body
    assert "RESUME DRAFT" in body
    assert drafted["cover_note"].strip() in body
    assert drafted["resume_draft"].strip() in body

    # Still exports once the student marks it applied.
    marked = client.post(f"/api/applications/{application_id}/applied", headers=headers)
    assert marked.status_code == 200, marked.text
    again = client.get(f"/api/applications/{application_id}/export", headers=headers)
    assert again.status_code == 200, again.text
    assert drafted["cover_note"].strip() in again.text

    other_session = {"X-Session-Id": str(uuid.uuid4())}
    isolated = client.get(
        f"/api/applications/{application_id}/export", headers=other_session
    )
    assert isolated.status_code == 404


def test_export_records_a_trace(client, headers, sample_pdf):
    drafted = _create_draft(client, headers, sample_pdf)
    application_id = drafted["application_id"]
    approved = client.post(f"/api/applications/{application_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    exported = client.get(f"/api/applications/{application_id}/export", headers=headers)
    assert exported.status_code == 200, exported.text

    traces = client.get("/api/traces", headers=headers).json()
    exports = [trace for trace in traces if trace["action"] == "export_drafts"]
    assert len(exports) == 1
    assert exports[0]["agent"] == "document"
    assert exports[0]["output"]["application_id"] == application_id

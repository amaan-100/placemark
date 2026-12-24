import time

from fastapi import APIRouter, Response
from sqlalchemy import select

from ..agents import orchestrator
from ..deps import DbSession, SessionId
from ..errors import AppError
from ..models import Application, Job, utcnow
from ..schemas import (
    ApplicationDeleteResponse,
    ApplicationListResponse,
    ApplicationOut,
    ApplicationUpdateRequest,
    AppliedResponse,
    ApproveResponse,
    DraftRequest,
    DraftResponse,
)
from ..services.calendar import slugify
from ..services.export import build_application_export
from ..services.resumes import latest_resume_or_error
from ..services.traces import record_audit, record_run, text_digest
from ..tools import html_to_text

router = APIRouter(prefix="/api/applications", tags=["applications"])


@router.post("/draft", response_model=DraftResponse, status_code=201)
async def draft_application(
    req: DraftRequest,
    db: DbSession,
    session_id: SessionId,
) -> DraftResponse:
    resume = latest_resume_or_error(db, session_id)
    job = db.get(Job, req.job_id)
    if job is None or job.session_id != session_id:
        raise AppError(404, "job_not_found", "Search for this job first.")

    raw_job = job.raw if isinstance(job.raw, dict) else {}
    description = html_to_text(
        raw_job.get("jobDescription") or raw_job.get("jobExcerpt") or ""
    )

    started = time.perf_counter()
    resume_draft, cover_note, llm_meta = await orchestrator.docs.draft(
        resume.text,
        {
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "skills": job.skills or [],
            "description": description,
        },
    )
    latency_ms = (time.perf_counter() - started) * 1000

    application = Application(
        session_id=session_id,
        job_id=job.id,
        company=job.company,
        title=job.title,
        url=job.url,
        deadline=job.deadline,
        status="PENDING_APPROVAL",
        resume_draft=resume_draft,
        cover_note=cover_note,
    )
    db.add(application)
    db.commit()
    db.refresh(application)

    record_run(
        db,
        session_id,
        agent="document",
        action="draft",
        output={
            "application_id": application.id,
            "job_id": job.id,
            "status": application.status,
            "llm": llm_meta,
        },
        latency_ms=latency_ms,
        input_text=f"{resume.text}\n{job.title}\n{job.company}",
    )
    record_audit(
        db,
        session_id,
        action="application_drafted",
        application_id=application.id,
        details={"status": application.status, "job_id": job.id},
    )

    return DraftResponse(
        application_id=application.id,
        status=application.status,
        resume_draft=application.resume_draft,
        cover_note=application.cover_note,
    )


@router.get("", response_model=ApplicationListResponse)
def list_applications(db: DbSession, session_id: SessionId) -> ApplicationListResponse:
    rows = list(
        db.scalars(
            select(Application)
            .where(Application.session_id == session_id)
            .order_by(Application.id.desc())
        )
    )
    return ApplicationListResponse(
        applications=[ApplicationOut.model_validate(row) for row in rows]
    )


@router.patch("/{app_id}", response_model=ApplicationOut)
def update_application(
    app_id: int,
    req: ApplicationUpdateRequest,
    db: DbSession,
    session_id: SessionId,
) -> ApplicationOut:
    application = db.get(Application, app_id)
    if application is None or application.session_id != session_id:
        raise AppError(404, "application_not_found", "Application not found.")

    if application.status not in ("PENDING_APPROVAL", "APPROVED", "APPLIED"):
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot edit an application in status {application.status}.",
        )

    provided = req.model_dump(exclude_unset=True)
    changed = {
        field: value
        for field, value in provided.items()
        if getattr(application, field) != value
    }
    if not changed:
        return ApplicationOut.model_validate(application)

    previous_status = application.status
    previous_deadline = application.deadline
    before_digests = {
        field: text_digest(getattr(application, field))
        for field in changed
        if isinstance(getattr(application, field), str)
    }
    for field, value in changed.items():
        setattr(application, field, value)

    approval_reset = previous_status in ("APPROVED", "APPLIED") and any(
        field in changed for field in ("resume_draft", "cover_note")
    )
    if approval_reset:
        application.status = "PENDING_APPROVAL"

    application.updated_at = utcnow()
    db.commit()
    db.refresh(application)

    record_audit(
        db,
        session_id,
        action="application_edited",
        application_id=application.id,
        details={
            "fields": sorted(changed),
            "previous_status": previous_status,
            "new_status": application.status,
            "approval_reset": approval_reset,
            "before_digests": before_digests,
            "after_digests": {
                field: text_digest(getattr(application, field))
                for field in changed
                if isinstance(getattr(application, field), str)
            },
            "lengths": {
                field: len(getattr(application, field))
                for field in changed
                if isinstance(getattr(application, field), str)
            },
            "deadline_before": previous_deadline,
            "deadline_after": application.deadline,
        },
    )

    return ApplicationOut.model_validate(application)


@router.post("/{app_id}/approve", response_model=ApproveResponse)
def approve_application(
    app_id: int,
    db: DbSession,
    session_id: SessionId,
) -> ApproveResponse:
    application = db.get(Application, app_id)
    if application is None or application.session_id != session_id:
        raise AppError(404, "application_not_found", "Application not found.")

    if application.status == "APPROVED":
        return ApproveResponse(
            application_id=application.id,
            status=application.status,
            message="Application was already approved.",
        )

    if application.status != "PENDING_APPROVAL":
        raise AppError(
            409,
            "invalid_status_transition",
            f"Cannot approve an application in status {application.status}.",
        )

    if not orchestrator.applications.approval_required():
        raise AppError(409, "approval_disabled", "Approval is not required for this application.")

    previous_status = application.status
    application.status = "APPROVED"
    application.updated_at = utcnow()
    db.commit()
    db.refresh(application)

    record_audit(
        db,
        session_id,
        action="application_approved",
        application_id=application.id,
        details={"from": previous_status, "to": application.status},
    )

    return ApproveResponse(
        application_id=application.id,
        status=application.status,
        message=(
            "Approved by student. External submission remains a deliberate next step."
        ),
    )


@router.post("/{app_id}/applied", response_model=AppliedResponse)
def mark_application_applied(
    app_id: int,
    db: DbSession,
    session_id: SessionId,
) -> AppliedResponse:
    """Record that the student says they sent the approved draft themselves.

    Placemark has no submission endpoint; this is the student's own record of
    what they did outside the app, sitting on top of the approval gate.
    """
    application = db.get(Application, app_id)
    if application is None or application.session_id != session_id:
        raise AppError(404, "application_not_found", "Application not found.")

    if application.status == "APPLIED":
        return AppliedResponse(
            application_id=application.id,
            status=application.status,
            message="Application was already marked as applied.",
        )

    if application.status != "APPROVED":
        raise AppError(
            409,
            "invalid_status_transition",
            "Approve the draft before marking it as applied.",
        )

    previous_status = application.status
    application.status = "APPLIED"
    application.updated_at = utcnow()
    db.commit()
    db.refresh(application)

    record_audit(
        db,
        session_id,
        action="application_marked_applied",
        application_id=application.id,
        details={"from": previous_status, "to": application.status},
    )

    return AppliedResponse(
        application_id=application.id,
        status=application.status,
        message=(
            "Marked as applied. This records that you sent it yourself; "
            "Placemark never submits anything on your behalf."
        ),
    )


@router.get("/{app_id}/export")
def export_application_documents(
    app_id: int,
    db: DbSession,
    session_id: SessionId,
) -> Response:
    """Download the approved cover note and resume draft as one text file."""
    application = db.get(Application, app_id)
    if application is None or application.session_id != session_id:
        raise AppError(404, "application_not_found", "Application not found.")

    if application.status not in ("APPROVED", "APPLIED"):
        raise AppError(
            409,
            "approval_required",
            "Approve the draft before exporting it.",
        )

    started = time.perf_counter()
    body = build_application_export(
        title=application.title,
        company=application.company,
        cover_note=application.cover_note,
        resume_draft=application.resume_draft,
        deadline=application.deadline,
    )
    latency_ms = (time.perf_counter() - started) * 1000

    record_run(
        db,
        session_id,
        agent="document",
        action="export_drafts",
        output={"application_id": application.id, "status": application.status},
        latency_ms=latency_ms,
    )

    filename = (
        f"placemark-{slugify(application.company)}-{slugify(application.title)}.txt"
    )
    return Response(
        content=body,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{app_id}", response_model=ApplicationDeleteResponse)
def delete_application(
    app_id: int,
    db: DbSession,
    session_id: SessionId,
) -> ApplicationDeleteResponse:
    application = db.get(Application, app_id)
    if application is None or application.session_id != session_id:
        raise AppError(404, "application_not_found", "Application not found.")

    record_audit(
        db,
        session_id,
        action="application_deleted",
        application_id=application.id,
        details={
            "status": application.status,
            "title": application.title,
            "company": application.company,
        },
    )
    db.delete(application)
    db.commit()

    return ApplicationDeleteResponse(deleted=1)

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class JobSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=160)
    location: str | None = Field(default=None, max_length=120)
    sort: Literal["fit", "newest", "pay", "near"] = "fit"

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Query must contain at least two non-space characters.")
        return cleaned

    @field_validator("location")
    @classmethod
    def clean_location(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class DraftRequest(BaseModel):
    job_id: int = Field(gt=0)


class InterviewStartRequest(BaseModel):
    goal: str = Field(min_length=2, max_length=160)

    @field_validator("goal")
    @classmethod
    def clean_goal(cls, value: str) -> str:
        return " ".join(value.split())


class InterviewAnswerRequest(BaseModel):
    interview_id: int = Field(gt=0)
    answer: str = Field(min_length=1, max_length=5000)

    @field_validator("answer")
    @classmethod
    def clean_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Answer cannot be empty.")
        return cleaned


class ResumeUploadResponse(BaseModel):
    resume_id: int
    filename: str
    facts: dict[str, Any]
    created_at: datetime


class ResumeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    facts: dict[str, Any]
    created_at: datetime


class JobOut(BaseModel):
    id: int
    title: str
    company: str
    location: str
    url: str
    skills: list[str]
    deadline: str | None
    match_score: int
    source: str
    snippet: str = ""
    posted_at: datetime | None = None
    seniority: str = ""
    employment_type: str = ""
    salary: str = ""
    attribution: str = ""
    reasons: list[str] = Field(default_factory=list)
    fit_reason: str = ""
    fit_source: str = "template"
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    pay_monthly_inr: int | None = None
    pay_label: str = ""


class JobSearchResponse(BaseModel):
    source: str
    cached: bool
    jobs: list[JobOut]
    hidden: dict[str, int] = Field(default_factory=dict)
    scanned: int = 0
    sources_checked: list[str] = Field(default_factory=list)
    sources_failed: list[str] = Field(default_factory=list)
    sort: str = "fit"
    reranked: bool = False


class DraftResponse(BaseModel):
    application_id: int
    status: str
    resume_draft: str
    cover_note: str


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int | None
    company: str
    title: str
    url: str
    deadline: str | None
    status: str
    resume_draft: str
    cover_note: str
    created_at: datetime
    updated_at: datetime


class ApplicationUpdateRequest(BaseModel):
    resume_draft: str | None = Field(default=None, max_length=20_000)
    cover_note: str | None = Field(default=None, max_length=8_000)
    deadline: str | None = Field(default=None, max_length=64)

    @field_validator("resume_draft", "cover_note")
    @classmethod
    def clean_draft(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Draft text cannot be empty.")
        return cleaned

    @field_validator("deadline")
    @classmethod
    def clean_deadline(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return date.fromisoformat(cleaned).isoformat()
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(cleaned).date().isoformat()
        except ValueError as exc:
            raise ValueError(
                "Deadline must be an ISO date (YYYY-MM-DD) or an ISO datetime string."
            ) from exc

    @model_validator(mode="after")
    def require_draft_field(self) -> "ApplicationUpdateRequest":
        if "deadline" in self.model_fields_set:
            return self
        if self.resume_draft is None and self.cover_note is None:
            raise ValueError("Provide at least one field to update.")
        return self


class ApplicationListResponse(BaseModel):
    applications: list[ApplicationOut]


class ApproveResponse(BaseModel):
    application_id: int
    status: str
    message: str


class AppliedResponse(BaseModel):
    application_id: int
    status: str
    message: str


class ApplicationDeleteResponse(BaseModel):
    deleted: int


class InterviewStartResponse(BaseModel):
    interview_id: int
    question: str
    status: str
    turn: int = 0
    max_turns: int = 3


class InterviewTurnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    turn_index: int
    question: str
    answer: str | None
    score: int | None
    feedback: str | None
    rubric: dict[str, Any]
    created_at: datetime


class InterviewAnswerResponse(BaseModel):
    interview_id: int
    turn: int
    max_turns: int
    score: int
    feedback: str
    rubric: dict[str, Any]
    next_question: str | None
    status: str


class InterviewDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal: str
    status: str
    turn_count: int
    max_turns: int
    weak_areas: list[str]
    turns: list[InterviewTurnOut]
    created_at: datetime
    updated_at: datetime


class InterviewSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal: str
    status: str
    turn_count: int
    max_turns: int
    weak_areas: list[str]
    created_at: datetime


class InterviewListResponse(BaseModel):
    interviews: list[InterviewSummaryOut]


class DashboardResponse(BaseModel):
    applications: int
    pending_approvals: int
    interviews: int
    approved: int
    applied: int


class SessionResponse(BaseModel):
    session_id: str
    created_at: datetime


class SessionDeleteResponse(BaseModel):
    deleted: int


class AuthUserResponse(BaseModel):
    id: str
    email: str
    display_name: str | None
    created_at: datetime


class AuthStatusResponse(BaseModel):
    enabled: bool
    user: AuthUserResponse | None


class HealthResponse(BaseModel):
    status: str
    agent: str
    approval_gate: bool


class LlmStatusResponse(BaseModel):
    enabled: bool
    available: bool


class AgentTraceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent: str
    action: str
    status: str
    latency_ms: int
    output: dict[str, Any]
    created_at: datetime


class ReminderOut(BaseModel):
    application_id: int
    title: str
    company: str
    deadline: str
    days_left: int
    kind: str


class ReminderListResponse(BaseModel):
    items: list[ReminderOut]
    overdue: int
    due_soon: int
    total: int

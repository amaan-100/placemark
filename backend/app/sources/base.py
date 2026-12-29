from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawJob:
    """One normalized listing from any source."""

    source: str
    external_id: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    skills: list[str] = field(default_factory=list)
    posted_at: datetime | None = None
    seniority: str = ""
    employment_type: str = ""
    salary: str = ""
    attribution: str = ""
    deadline: str | None = None
    raw: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "external_id": self.external_id,
            "title": self.title,
            "company": self.company,
            "location": self.location or "Unspecified",
            "url": self.url,
            "description": self.description,
            "skills": self.skills,
            "posted_at": self.posted_at,
            "seniority": self.seniority,
            "employment_type": self.employment_type,
            "salary": self.salary,
            "attribution": self.attribution,
            "deadline": self.deadline,
            "raw": self.raw,
        }


@dataclass
class SourceOutcome:
    jobs: list[dict] = field(default_factory=list)
    ok: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)

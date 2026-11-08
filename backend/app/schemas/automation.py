from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
)

AutomationText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
AutomationStatus = Literal[
    "running",
    "completed",
    "partial",
    "failed",
    "source_unconfigured",
]
AutomationSourceStatus = Literal[
    "completed",
    "failed",
    "source_requires_manual_access",
    "rate_limited",
    "not_configured",
]


class AutomationSearchRequest(BaseModel):
    keywords: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]],
        Field(min_length=1, max_length=5),
    ]
    location: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    experience_level: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None
    skills: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]],
        Field(max_length=20),
    ] = Field(default_factory=list)
    resume_id: int | None = Field(default=None, gt=0)
    max_results: int = Field(default=10, ge=1, le=50)

    model_config = ConfigDict(extra="forbid")

    @field_validator("keywords", "skills")
    @classmethod
    def remove_duplicate_values(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        unique: list[str] = []
        for value in values:
            normalized = value.casefold()
            if normalized not in seen:
                unique.append(value)
                seen.add(normalized)
        return unique


class AutomationJobResult(BaseModel):
    title: AutomationText
    company: AutomationText
    location: str | None = None
    description: str
    job_url: HttpUrl
    source: AutomationText
    source_job_id: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    posted_at: datetime | None = None
    application_deadline: datetime | None = None
    apply_url: HttpUrl | None = None
    work_mode: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    department: str | None = None
    team: str | None = None
    matched_skills: list[str] = Field(default_factory=list)
    saved_job_id: int | None = None
    duplicate: bool = False


class AutomationSourceResult(BaseModel):
    source: str
    status: AutomationSourceStatus
    discovered_count: int = Field(ge=0)
    message: str | None = None


class AutomationSummary(BaseModel):
    automation_id: UUID
    status: AutomationStatus
    discovered_count: int = Field(ge=0)
    filtered_count: int = Field(ge=0)
    saved_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    save_failed_count: int = Field(ge=0)
    sources: list[AutomationSourceResult]
    started_at: datetime
    completed_at: datetime


class AutomationRunResponse(AutomationSummary):
    results: list[AutomationJobResult]


class AutomationHistoryResponse(BaseModel):
    automations: list[AutomationSummary]
    total: int

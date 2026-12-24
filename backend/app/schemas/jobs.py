from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

from app.core.application_status import ApplicationStatus


class JobCreateRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    location: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    job_url: HttpUrl | None = None
    apply_url: HttpUrl | None = None
    provider: str | None = None
    external_job_id: str | None = None
    source_type: str | None = None
    sources: list[str] = Field(default_factory=list)
    fetched_at: datetime | None = None
    posted_at: datetime | None = None
    application_deadline: datetime | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    work_mode: str | None = None
    department: str | None = None
    team: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    application_status: ApplicationStatus = ApplicationStatus.SAVED


class JobResponse(BaseModel):
    id: int
    title: str
    company: str
    location: str | None
    description: str
    job_url: str | None
    apply_url: str | None = None
    provider: str | None = None
    external_job_id: str | None = None
    source_type: str | None = None
    sources: list[str] = Field(default_factory=list)
    fetched_at: datetime | None = None
    posted_at: datetime | None = None
    application_deadline: datetime | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    work_mode: str | None = None
    department: str | None = None
    team: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    notes: str | None = None
    is_archived: bool = False
    has_application: bool = True
    created_at: datetime
    application_status: ApplicationStatus

    model_config = ConfigDict(from_attributes=True)


class JobSummaryResponse(BaseModel):
    id: int
    title: str
    company: str
    location: str | None
    description: str
    job_url: str | None
    apply_url: str | None = None
    provider: str | None = None
    external_job_id: str | None = None
    source_type: str | None = None
    notes: str | None = None
    application_deadline: datetime | None = None
    is_archived: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class JobListResponse(BaseModel):
    jobs: list[JobResponse]
    total: int


class JobDeleteResponse(BaseModel):
    message: str


class ApplicationStatusUpdate(BaseModel):
    status: ApplicationStatus
    notes: Annotated[str | None, StringConstraints(max_length=1000)] = None


class ApplicationResponse(BaseModel):
    id: int
    job_id: int
    status: ApplicationStatus
    applied_at: datetime | None
    created_at: datetime
    updated_at: datetime
    job: JobSummaryResponse

    model_config = ConfigDict(from_attributes=True)


class ApplicationListResponse(BaseModel):
    applications: list[ApplicationResponse]
    total: int


class ApplicationDeleteResponse(BaseModel):
    message: str


class ApplicationStatusHistoryResponse(BaseModel):
    id: int
    previous_status: ApplicationStatus | None
    new_status: ApplicationStatus
    changed_at: datetime
    notes: str | None

    model_config = ConfigDict(from_attributes=True)


class ApplicationStatusHistoryListResponse(BaseModel):
    history: list[ApplicationStatusHistoryResponse]
    total: int


class ApplicationActivityResponse(BaseModel):
    id: int
    event_type: str
    description: str
    event_metadata: dict[str, object] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApplicationActivityListResponse(BaseModel):
    activities: list[ApplicationActivityResponse]
    total: int

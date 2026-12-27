from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

from app.core.application_status import ApplicationStatus

JobProvider = Literal[
    "himalayas",
    "jobicy",
    "remotive",
    "arbeitnow",
    "greenhouse",
    "lever",
    "ashby",
    "linkedin",
    "indeed",
    "naukri",
    "wellfound",
    "internshala",
    "foundit",
]
EmploymentType = Literal[
    "full_time",
    "part_time",
    "internship",
    "contract",
    "temporary",
]
WorkMode = Literal["remote", "hybrid", "onsite"]
SortOrder = Literal["relevant", "newest", "match_score", "company"]
ProviderStatus = Literal[
    "active",
    "unavailable",
    "requires_configuration",
    "requires_authorization",
    "disabled",
    "error",
]

SearchText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]


class JobSearchRequest(BaseModel):
    keywords: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None
    company: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None
    location: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None
    skills: list[SearchText] = Field(default_factory=list, max_length=20)
    employment_types: list[EmploymentType] = Field(default_factory=list, max_length=5)
    experience_levels: list[SearchText] = Field(default_factory=list, max_length=8)
    work_modes: list[WorkMode] = Field(default_factory=list, max_length=3)
    sources: list[JobProvider] = Field(
        default_factory=lambda: [
            "himalayas",
            "jobicy",
            "remotive",
            "arbeitnow",
            "greenhouse",
            "lever",
            "ashby",
            "linkedin",
            "indeed",
            "naukri",
            "wellfound",
            "internshala",
            "foundit",
        ],
        min_length=1,
        max_length=13,
    )
    posted_within_days: int | None = Field(default=None, ge=1, le=30)
    salary_min: float | None = Field(default=None, ge=0, le=100_000_000)
    salary_max: float | None = Field(default=None, ge=0, le=100_000_000)
    salary_currency: Annotated[str | None, StringConstraints(pattern=r"^[A-Z]{3}$")] = None
    salary_period: Literal["hour", "month", "year"] | None = None
    page: int = Field(default=1, ge=1, le=10_000)
    page_size: int = Field(default=20, ge=1, le=50)
    refresh: bool = False
    resume_id: int | None = Field(default=None, gt=0)
    sort: SortOrder = "relevant"

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def salary_range_is_valid(self):
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("salary_min cannot exceed salary_max.")
        if any(value is not None for value in (self.salary_min, self.salary_max)) and (
            self.salary_currency is None or self.salary_period is None
        ):
            raise ValueError(
                "Salary filters require both currency and salary period."
            )
        if not any((self.keywords, self.company, self.location, self.skills)):
            raise ValueError(
                "Provide keywords, company, location, or at least one skill."
            )
        return self


class ProviderCapability(BaseModel):
    provider: JobProvider
    display_name: str
    integration_type: Literal["public_api", "external_search"]
    status: ProviderStatus
    supports_live_results: bool
    requires_credentials: bool = False
    configured_boards: int = 0
    message: str | None = None
    search_url: HttpUrl | None = None


class DiscoveredJob(BaseModel):
    id: str
    provider: JobProvider
    sources: list[str] = Field(default_factory=list)
    external_job_id: str | None = None
    title: str
    company: str
    location: str | None = None
    description: str = ""
    employment_type: EmploymentType | None = None
    experience_level: str | None = None
    work_mode: WorkMode | None = None
    department: str | None = None
    team: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    posted_at: datetime | None = None
    application_deadline: datetime | None = None
    job_url: HttpUrl
    apply_url: HttpUrl | None = None
    source_type: Literal["public_api"] = "public_api"
    fetched_at: datetime
    is_expired: bool | None = None
    match_score: int | None = Field(default=None, ge=0, le=100)
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    experience_compatibility: Literal[
        "compatible",
        "incompatible",
        "unknown",
    ] = "unknown"
    relevant_resume_highlights: list[str] = Field(default_factory=list)
    match_explanation: str | None = None
    duplicate_count: int = Field(default=1, ge=1)
    saved_job_id: int | None = None


class ExternalSearchLink(BaseModel):
    provider: JobProvider
    display_name: str
    integration_type: Literal["external_search"] = "external_search"
    status: ProviderStatus
    supports_live_results: Literal[False] = False
    search_url: HttpUrl


class JobSearchResponse(BaseModel):
    jobs: list[DiscoveredJob]
    total: int
    page: int
    page_size: int
    fetched_at: datetime
    resume_id: int | None = None
    providers: list[ProviderCapability]
    external_searches: list[ExternalSearchLink]


class JobDiscoveryStatusResponse(BaseModel):
    enabled: bool
    providers: list[ProviderCapability]
    checked_at: datetime


class DiscoveredJobSaveRequest(BaseModel):
    provider: Literal[
        "himalayas",
        "jobicy",
        "remotive",
        "arbeitnow",
        "greenhouse",
        "lever",
        "ashby",
    ]
    external_job_id: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=100)] = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    location: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=255)] = None
    description: Annotated[str, StringConstraints(max_length=12000)] = ""
    job_url: HttpUrl
    apply_url: HttpUrl | None = None
    employment_type: EmploymentType | None = None
    experience_level: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=100)] = None
    work_mode: WorkMode | None = None
    department: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=255)] = None
    team: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=255)] = None
    skills: list[SearchText] = Field(default_factory=list, max_length=50)
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: Annotated[str | None, StringConstraints(pattern=r"^[A-Z]{3}$")] = None
    salary_period: str | None = None
    posted_at: datetime | None = None
    application_deadline: datetime | None = None
    sources: list[str] = Field(default_factory=list, max_length=13)
    fetched_at: datetime | None = None
    application_status: ApplicationStatus = ApplicationStatus.SAVED

    model_config = ConfigDict(extra="forbid")


class SavedJobUpdateRequest(BaseModel):
    notes: Annotated[str | None, StringConstraints(max_length=5000)] = None
    application_deadline: datetime | None = None
    is_archived: bool | None = None
    status: ApplicationStatus | None = None

    model_config = ConfigDict(extra="forbid")

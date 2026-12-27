from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.job_match import JobMatchAssessment
from app.schemas.jobs import ApplicationStatus


class JobRecommendation(JobMatchAssessment):
    job_id: int
    title: str
    company: str
    location: str | None
    job_url: str | None
    created_at: datetime
    application_status: ApplicationStatus
    match_score: int = Field(ge=0, le=100)
    score_method: str
    explanation: str
    learning_suggestions: list[str]


class JobRecommendationsResponse(BaseModel):
    resume_id: int
    resume_file_name: str
    total_jobs: int
    jobs_evaluated: int
    skipped_jobs: int
    offset: int
    limit: int
    has_more: bool
    recommendations: list[JobRecommendation]


class ExtractedResumeProfile(BaseModel):
    technical_skills: list[str] = Field(default_factory=list)
    soft_skills: list[str] = Field(default_factory=list)
    experience_years: float | None = None
    experience_level: str | None = None
    education: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    suggested_roles: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class MatchBreakdown(BaseModel):
    skill_score: int = Field(ge=0, le=100)
    skills_detected_in_job: int = Field(ge=0)
    role_score: int = Field(ge=0, le=100)
    experience_score: int = Field(ge=0, le=100)
    keyword_score: int = Field(ge=0, le=100)
    education_score: int = Field(ge=0, le=100)
    preference_score: int = Field(ge=0, le=100)


class DeterministicJobRecommendation(BaseModel):
    job_id: int
    title: str
    company: str
    location: str | None = None
    job_url: str | None = None
    apply_url: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    work_mode: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    created_at: datetime
    application_status: str = "Saved"
    has_application: bool = False
    provider: str | None = None
    source_type: str | None = None
    match_score: int = Field(ge=0, le=100)
    score_method: str
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    experience_relevance: int = Field(ge=0, le=100)
    experience_compatibility: Literal["compatible", "incompatible", "unknown"] = "unknown"
    relevant_experience: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    learning_suggestions: list[str] = Field(default_factory=list)
    explanation: str
    breakdown: MatchBreakdown


class DeterministicRecommendationsResponse(BaseModel):
    resume_id: int
    resume_file_name: str
    status: str
    error: str | None = None
    persisted: bool = False
    matched_at: datetime | None = None
    extracted_profile: ExtractedResumeProfile
    total_jobs: int
    filtered_total: int
    jobs_evaluated: int
    skipped_jobs: int
    offset: int
    limit: int
    has_more: bool
    recommendations: list[DeterministicJobRecommendation]


class ResumeMatchStatusResponse(BaseModel):
    resume_id: int
    resume_file_name: str
    status: str
    extracted_profile: ExtractedResumeProfile
    matched_count: int = 0
    matched_at: datetime | None = None
    error: str | None = None
    persisted: bool = False


class RefreshMatchesRequest(BaseModel):
    resume_id: int | None = Field(default=None, gt=0)
    extra_skills: list[str] = Field(default_factory=list, max_length=30)


class RefreshMatchesResponse(BaseModel):
    resume_id: int
    status: str
    matched_count: int = 0
    matched_at: datetime | None = None
    error: str | None = None
    persisted: bool = False
    extracted_profile: ExtractedResumeProfile

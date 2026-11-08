from datetime import datetime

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

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from app.core.application_status import ApplicationStatus
from app.schemas.recommendations import JobRecommendation


class DashboardActivity(BaseModel):
    activity_type: Literal[
        "resume_uploaded",
        "application_status",
        "application_activity",
    ]
    title: str
    description: str
    related_id: int
    occurred_at: datetime
    application_id: int | None = None
    event_type: str | None = None
    activity_id: int | None = None

    @field_validator("occurred_at")
    @classmethod
    def normalize_sqlite_datetime(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=ZoneInfo("UTC")) if value.tzinfo is None else value


class DashboardAnalysisSummary(BaseModel):
    id: int
    created_at: datetime
    overall_score: int
    ats_compatibility: int


class DashboardResume(BaseModel):
    id: int
    file_name: str
    uploaded_at: datetime
    version_number: int
    is_primary: bool
    latest_analysis: DashboardAnalysisSummary | None = None


class DashboardInterviewPreview(BaseModel):
    id: int
    application_id: int
    title: str
    interview_type: str
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: str
    status: str
    job_title: str
    company: str
    meeting_url: str | None
    location: str | None

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def normalize_sqlite_datetime(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=ZoneInfo("UTC")) if value.tzinfo is None else value


class DashboardReminderPreview(BaseModel):
    id: int
    application_id: int | None
    title: str
    reminder_type: str
    remind_at: datetime
    snoozed_until: datetime | None
    timezone: str
    job_title: str | None
    company: str | None

    @field_validator("remind_at", "snoozed_until")
    @classmethod
    def normalize_sqlite_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=ZoneInfo("UTC")) if value.tzinfo is None else value


class DashboardSummaryResponse(BaseModel):
    resume_count: int
    job_count: int
    application_count: int
    interview_count: int
    offer_count: int
    recent_activities: list[DashboardActivity]
    application_status_summary: dict[ApplicationStatus, int]
    latest_resume: DashboardResume | None
    primary_resume: DashboardResume | None = None
    recommendations_preview: list[JobRecommendation]
    upcoming_interviews: list[DashboardInterviewPreview] = Field(default_factory=list)
    overdue_reminders: list[DashboardReminderPreview] = Field(default_factory=list)

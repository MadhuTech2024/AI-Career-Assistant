from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from app.models import Application, ApplicationActivity

ActivityEventType = Literal[
    "application_created",
    "status_changed",
    "interview_scheduled",
    "interview_rescheduled",
    "interview_completed",
    "interview_cancelled",
    "reminder_created",
    "reminder_completed",
    "reminder_rescheduled",
    "reminder_cancelled",
    "reminder_updated",
    "note_added",
    "offer_received",
    "application_rejected",
    "application_withdrawn",
    "application_archived",
    "application_restored",
]

ACTIVITY_TITLES = {
    "application_created": "Application saved",
    "status_changed": "Application status changed",
    "interview_scheduled": "Interview scheduled",
    "interview_rescheduled": "Interview rescheduled",
    "interview_completed": "Interview completed",
    "interview_cancelled": "Interview cancelled",
    "reminder_created": "Reminder created",
    "reminder_completed": "Reminder completed",
    "reminder_rescheduled": "Reminder rescheduled",
    "reminder_cancelled": "Reminder cancelled",
    "reminder_updated": "Reminder updated",
    "note_added": "Application note updated",
    "offer_received": "Offer received",
    "application_rejected": "Application rejected",
    "application_withdrawn": "Application withdrawn",
    "application_archived": "Application archived",
    "application_restored": "Application restored",
}


class ActivityApplicationSummary(BaseModel):
    id: int
    job_id: int
    job_title: str
    company: str
    status: str
    is_archived: bool


class ApplicationActivityTimelineItem(BaseModel):
    id: int
    event_type: ActivityEventType
    title: str
    description: str
    timestamp: datetime
    created_at: datetime
    event_metadata: dict[str, object] | None
    related_application: ActivityApplicationSummary
    related_interview_id: int | None = None
    related_reminder_id: int | None = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_record(
        cls,
        activity: ApplicationActivity,
        application: Application,
    ) -> "ApplicationActivityTimelineItem":
        metadata = activity.event_metadata or {}
        interview_id = metadata.get("interview_id")
        reminder_id = metadata.get("reminder_id")
        job = application.job
        occurred_at = activity.created_at
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=ZoneInfo("UTC"))
        summary = ActivityApplicationSummary(
            id=application.id,
            job_id=job.id,
            job_title=job.title,
            company=job.company,
            status=application.status,
            is_archived=job.is_archived,
        )
        return cls(
            id=activity.id,
            event_type=activity.event_type,
            title=ACTIVITY_TITLES[activity.event_type],
            description=activity.description,
            timestamp=occurred_at,
            created_at=occurred_at,
            event_metadata=metadata,
            related_application=summary,
            related_interview_id=(
                interview_id
                if isinstance(interview_id, int) and not isinstance(interview_id, bool)
                else None
            ),
            related_reminder_id=(
                reminder_id
                if isinstance(reminder_id, int) and not isinstance(reminder_id, bool)
                else None
            ),
        )


class ApplicationActivityTimelineResponse(BaseModel):
    activities: list[ApplicationActivityTimelineItem]
    total: int
    limit: int
    offset: int

from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Application,
    ApplicationActivity,
    Interview,
    Job,
)
from app.schemas.interviews import (
    InterviewCreateRequest,
    InterviewRescheduleRequest,
    InterviewUpdateRequest,
)

InterviewSortOrder = Literal["asc", "desc"]


class InterviewError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _serialize_schedule(
    start: datetime,
    end: datetime,
    timezone: str,
) -> dict[str, str]:
    zone = ZoneInfo(timezone)
    return {
        "scheduled_start": _utc(start).astimezone(zone).isoformat(),
        "scheduled_end": _utc(end).astimezone(zone).isoformat(),
        "timezone": timezone,
    }


def _owned_application(
    db: Session,
    user_id: int,
    application_id: int,
) -> Application:
    application = db.scalar(
        select(Application)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.id == application_id,
            Application.user_id == user_id,
            Job.user_id == user_id,
        )
    )
    if application is None:
        raise InterviewError(
            404,
            "application_not_found",
            "Application not found.",
        )
    return application


def _owned_interview(
    db: Session,
    user_id: int,
    interview_id: int,
) -> Interview:
    interview = db.scalar(
        select(Interview)
        .where(
            Interview.id == interview_id,
            Interview.user_id == user_id,
        )
        .options(
            joinedload(Interview.application).joinedload(Application.job),
        )
    )
    if interview is None:
        raise InterviewError(404, "interview_not_found", "Interview not found.")
    return interview


def _application_activity(
    *,
    user_id: int,
    application_id: int,
    interview_id: int,
    event_type: str,
    description: str,
    metadata: dict[str, object],
    created_at: datetime,
) -> ApplicationActivity:
    return ApplicationActivity(
        user_id=user_id,
        application_id=application_id,
        event_type=event_type,
        description=description,
        event_metadata={"interview_id": interview_id, **metadata},
        created_at=created_at,
    )


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InterviewError(
            409,
            "duplicate_interview",
            "An interview with this application, start time, and title already exists.",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        raise


def create_interview(
    db: Session,
    user_id: int,
    payload: InterviewCreateRequest,
) -> Interview:
    application = _owned_application(db, user_id, payload.application_id)
    now = datetime.now(UTC)
    start = _utc(payload.scheduled_start)
    end = _utc(payload.scheduled_end)
    interview = Interview(
        user_id=user_id,
        application_id=application.id,
        title=payload.title,
        interview_type=payload.interview_type,
        scheduled_start=start,
        scheduled_end=end,
        timezone=payload.timezone,
        interviewer_name=payload.interviewer_name,
        interviewer_email=str(payload.interviewer_email)
        if payload.interviewer_email
        else None,
        meeting_url=str(payload.meeting_url) if payload.meeting_url else None,
        location=payload.location,
        preparation_notes=payload.preparation_notes,
        status="scheduled",
    )
    try:
        db.add(interview)
        db.flush()
        schedule = _serialize_schedule(start, end, payload.timezone)
        db.add(
            _application_activity(
                user_id=user_id,
                application_id=application.id,
                interview_id=interview.id,
                event_type="interview_scheduled",
                description=f"{payload.title} scheduled for {schedule['scheduled_start']}.",
                metadata={"new_schedule": schedule},
                created_at=now,
            )
        )
        _commit(db)
    except IntegrityError as exc:
        db.rollback()
        raise InterviewError(
            409,
            "duplicate_interview",
            "An interview with this application, start time, and title already exists.",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        raise
    return _owned_interview(db, user_id, interview.id)


def list_interviews(
    db: Session,
    user_id: int,
    *,
    status: str | None = None,
    interview_type: str | None = None,
    application_id: int | None = None,
    sort: InterviewSortOrder = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Interview], int]:
    filters = [Interview.user_id == user_id]
    if status is not None:
        filters.append(Interview.status == status)
    if interview_type is not None:
        filters.append(Interview.interview_type == interview_type)
    if application_id is not None:
        _owned_application(db, user_id, application_id)
        filters.append(Interview.application_id == application_id)
    total = db.scalar(
        select(func.count(Interview.id)).where(*filters)
    ) or 0
    ordering = (
        Interview.scheduled_start.asc()
        if sort == "asc"
        else Interview.scheduled_start.desc()
    )
    rows = db.scalars(
        select(Interview)
        .where(*filters)
        .options(joinedload(Interview.application).joinedload(Application.job))
        .order_by(ordering, Interview.id.asc())
        .limit(limit)
        .offset(offset)
    ).unique()
    return list(rows), total


def get_interview(db: Session, user_id: int, interview_id: int) -> Interview:
    return _owned_interview(db, user_id, interview_id)


def update_interview(
    db: Session,
    user_id: int,
    interview_id: int,
    payload: InterviewUpdateRequest,
) -> Interview:
    interview = _owned_interview(db, user_id, interview_id)
    if interview.status in {"completed", "cancelled"}:
        raise InterviewError(
            409,
            "interview_not_editable",
            "Completed or cancelled interviews cannot be edited.",
        )
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "interviewer_email" and value is not None:
            value = str(value)
        elif field == "meeting_url" and value is not None:
            value = str(value)
        setattr(interview, field, value)
    _commit(db)
    return _owned_interview(db, user_id, interview_id)


def reschedule_interview(
    db: Session,
    user_id: int,
    interview_id: int,
    payload: InterviewRescheduleRequest,
) -> Interview:
    interview = _owned_interview(db, user_id, interview_id)
    if interview.status in {"completed", "cancelled"}:
        raise InterviewError(
            409,
            "interview_not_reschedulable",
            "Completed or cancelled interviews cannot be rescheduled.",
        )

    new_start = _utc(payload.scheduled_start)
    new_end = _utc(payload.scheduled_end)
    old_schedule = _serialize_schedule(
        interview.scheduled_start,
        interview.scheduled_end,
        interview.timezone,
    )
    new_schedule = _serialize_schedule(new_start, new_end, payload.timezone)
    if old_schedule == new_schedule:
        return interview

    now = datetime.now(UTC)
    interview.scheduled_start = new_start
    interview.scheduled_end = new_end
    interview.timezone = payload.timezone
    interview.status = "rescheduled"
    db.add(
        _application_activity(
            user_id=user_id,
            application_id=interview.application_id,
            interview_id=interview.id,
            event_type="interview_rescheduled",
            description=f"{interview.title} rescheduled for {new_schedule['scheduled_start']}.",
            metadata={
                "previous_schedule": old_schedule,
                "new_schedule": new_schedule,
            },
            created_at=now,
        )
    )
    _commit(db)
    return _owned_interview(db, user_id, interview_id)


def complete_interview(
    db: Session,
    user_id: int,
    interview_id: int,
) -> Interview:
    return _change_interview_status(
        db,
        user_id,
        interview_id,
        new_status="completed",
        event_type="interview_completed",
        description_suffix="marked completed",
    )


def cancel_interview(
    db: Session,
    user_id: int,
    interview_id: int,
) -> Interview:
    return _change_interview_status(
        db,
        user_id,
        interview_id,
        new_status="cancelled",
        event_type="interview_cancelled",
        description_suffix="cancelled",
    )


def _change_interview_status(
    db: Session,
    user_id: int,
    interview_id: int,
    *,
    new_status: Literal["completed", "cancelled"],
    event_type: str,
    description_suffix: str,
) -> Interview:
    interview = _owned_interview(db, user_id, interview_id)
    if interview.status == new_status:
        return interview
    if interview.status in {"completed", "cancelled"}:
        raise InterviewError(
            409,
            "interview_already_closed",
            "A completed or cancelled interview cannot change lifecycle state.",
        )

    now = datetime.now(UTC)
    interview.status = new_status
    schedule = _serialize_schedule(
        interview.scheduled_start,
        interview.scheduled_end,
        interview.timezone,
    )
    db.add(
        _application_activity(
            user_id=user_id,
            application_id=interview.application_id,
            interview_id=interview.id,
            event_type=event_type,
            description=f"{interview.title} {description_suffix}.",
            metadata={"schedule": schedule},
            created_at=now,
        )
    )
    _commit(db)
    return _owned_interview(db, user_id, interview_id)

from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models import Application, ApplicationActivity, Job, Reminder
from app.schemas.reminders import (
    ReminderCreateRequest,
    ReminderState,
    ReminderUpdateRequest,
)

ReminderSortOrder = Literal["asc", "desc"]


class ReminderError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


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
        raise ReminderError(404, "application_not_found", "Application not found.")
    return application


def _owned_reminder(db: Session, user_id: int, reminder_id: int) -> Reminder:
    reminder = db.scalar(
        select(Reminder)
        .where(
            Reminder.id == reminder_id,
            Reminder.user_id == user_id,
        )
        .options(joinedload(Reminder.application).joinedload(Application.job))
    )
    if reminder is None:
        raise ReminderError(404, "reminder_not_found", "Reminder not found.")
    return reminder


def _event(
    reminder: Reminder,
    *,
    event_type: str,
    description: str,
    metadata: dict[str, object] | None = None,
    created_at: datetime,
) -> ApplicationActivity | None:
    if reminder.application_id is None:
        return None
    return ApplicationActivity(
        user_id=reminder.user_id,
        application_id=reminder.application_id,
        event_type=event_type,
        description=description,
        event_metadata={"reminder_id": reminder.id, **(metadata or {})},
        created_at=created_at,
    )


def _commit(db: Session) -> None:
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise


def _schedule_metadata(
    remind_at: datetime,
    timezone: str,
    snoozed_until: datetime | None = None,
) -> dict[str, str]:
    zone = ZoneInfo(timezone)
    schedule = {
        "remind_at": _utc(remind_at).astimezone(zone).isoformat(),
        "timezone": timezone,
    }
    if snoozed_until is not None:
        schedule["snoozed_until"] = _utc(snoozed_until).astimezone(zone).isoformat()
    return schedule


def _state(reminder: Reminder, now: datetime) -> str:
    if reminder.status == "completed":
        return "completed"
    if reminder.status == "cancelled":
        return "cancelled"
    if reminder.snoozed_until is not None and _utc(reminder.snoozed_until) > now:
        return "snoozed"
    actionable_at = _utc(reminder.snoozed_until or reminder.remind_at)
    if actionable_at > now:
        return "upcoming"
    if actionable_at == now:
        return "due"
    return "overdue"


def reminder_response(reminder: Reminder, *, now: datetime | None = None) -> dict:
    current_time = now or datetime.now(UTC)
    actionable_at = _utc(reminder.snoozed_until or reminder.remind_at)
    return {
        "id": reminder.id,
        "application_id": reminder.application_id,
        "title": reminder.title,
        "description": reminder.description,
        "reminder_type": reminder.reminder_type,
        "remind_at": reminder.remind_at,
        "timezone": reminder.timezone,
        "status": reminder.status,
        "completed_at": reminder.completed_at,
        "snoozed_until": reminder.snoozed_until,
        "created_at": reminder.created_at,
        "updated_at": reminder.updated_at,
        "application": reminder.application,
        "actionable_at": actionable_at,
        "state": _state(reminder, current_time),
    }


def create_reminder(
    db: Session,
    user_id: int,
    payload: ReminderCreateRequest,
) -> Reminder:
    application = (
        _owned_application(db, user_id, payload.application_id)
        if payload.application_id is not None
        else None
    )
    now = datetime.now(UTC)
    reminder = Reminder(
        user_id=user_id,
        application_id=application.id if application is not None else None,
        title=payload.title,
        description=payload.description,
        reminder_type=payload.reminder_type,
        remind_at=_utc(payload.remind_at),
        timezone=payload.timezone,
        status="pending",
    )
    db.add(reminder)
    try:
        db.flush()
        event = _event(
            reminder,
            event_type="reminder_created",
            description=f"Reminder created: {reminder.title}.",
            metadata={"schedule": _schedule_metadata(reminder.remind_at, reminder.timezone)},
            created_at=now,
        )
        if event is not None:
            db.add(event)
        _commit(db)
    except SQLAlchemyError:
        db.rollback()
        raise
    return _owned_reminder(db, user_id, reminder.id)


def get_reminder(db: Session, user_id: int, reminder_id: int) -> Reminder:
    return _owned_reminder(db, user_id, reminder_id)


def list_reminders(
    db: Session,
    user_id: int,
    *,
    state: ReminderState = "all",
    reminder_type: str | None = None,
    application_id: int | None = None,
    sort: ReminderSortOrder = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Reminder], int]:
    now = datetime.now(UTC)
    actionable_at = func.coalesce(Reminder.snoozed_until, Reminder.remind_at)
    filters = [Reminder.user_id == user_id]
    if state == "upcoming":
        filters.extend((Reminder.status == "pending", actionable_at > now))
    elif state == "due":
        filters.extend((Reminder.status == "pending", actionable_at == now))
    elif state == "overdue":
        filters.extend((Reminder.status == "pending", actionable_at < now))
    elif state == "snoozed":
        filters.extend(
            (
                Reminder.status == "pending",
                Reminder.snoozed_until.is_not(None),
                Reminder.snoozed_until > now,
            )
        )
    elif state in {"completed", "cancelled"}:
        filters.append(Reminder.status == state)
    if reminder_type:
        filters.append(Reminder.reminder_type == reminder_type)
    if application_id is not None:
        _owned_application(db, user_id, application_id)
        filters.append(Reminder.application_id == application_id)
    total = db.scalar(
        select(func.count(Reminder.id)).where(*filters)
    ) or 0
    order = actionable_at.asc() if sort == "asc" else actionable_at.desc()
    rows = db.scalars(
        select(Reminder)
        .where(*filters)
        .options(joinedload(Reminder.application).joinedload(Application.job))
        .order_by(order, Reminder.id.asc())
        .limit(limit)
        .offset(offset)
    ).unique()
    return list(rows), total


def update_reminder(
    db: Session,
    user_id: int,
    reminder_id: int,
    payload: ReminderUpdateRequest,
) -> Reminder:
    reminder = _owned_reminder(db, user_id, reminder_id)
    if reminder.status != "pending":
        raise ReminderError(
            409,
            "reminder_not_pending",
            "Only pending reminders can be edited.",
        )
    updates = payload.model_dump(exclude_unset=True)
    was_schedule_changed = (
        "remind_at" in updates
        and (
            _utc(reminder.remind_at) != _utc(updates["remind_at"])
            or reminder.timezone != updates["timezone"]
        )
    )
    changed = False
    for field in ("title", "description", "reminder_type"):
        if field in updates and getattr(reminder, field) != updates[field]:
            setattr(reminder, field, updates[field])
            changed = True
    if was_schedule_changed:
        old_schedule = _schedule_metadata(
            reminder.remind_at,
            reminder.timezone,
            reminder.snoozed_until,
        )
        reminder.remind_at = _utc(updates["remind_at"])
        reminder.timezone = updates["timezone"]
        reminder.snoozed_until = None
        changed = True
        new_schedule = _schedule_metadata(reminder.remind_at, reminder.timezone)
    if changed:
        now = datetime.now(UTC)
        if reminder.application_id is not None:
            event = _event(
                reminder,
                event_type="reminder_rescheduled" if was_schedule_changed else "reminder_updated",
                description=(
                    "Reminder rescheduled."
                    if was_schedule_changed
                    else f"Reminder details updated: {reminder.title}."
                ),
                metadata=(
                    {"previous_schedule": old_schedule, "new_schedule": new_schedule}
                    if was_schedule_changed
                    else {"reminder_type": reminder.reminder_type}
                ),
                created_at=now,
            )
            if event is not None:
                db.add(event)
        _commit(db)
    return _owned_reminder(db, user_id, reminder_id)


def complete_reminder(db: Session, user_id: int, reminder_id: int) -> Reminder:
    reminder = _owned_reminder(db, user_id, reminder_id)
    if reminder.status == "completed":
        return reminder
    if reminder.status == "cancelled":
        raise ReminderError(
            409,
            "reminder_cancelled",
            "A cancelled reminder cannot be completed.",
        )
    now = datetime.now(UTC)
    reminder.status = "completed"
    reminder.completed_at = now
    event = _event(
        reminder,
        event_type="reminder_completed",
        description=f"Reminder completed: {reminder.title}.",
        metadata={"completed_at": now.isoformat()},
        created_at=now,
    )
    if event is not None:
        db.add(event)
    _commit(db)
    return _owned_reminder(db, user_id, reminder_id)


def cancel_reminder(db: Session, user_id: int, reminder_id: int) -> Reminder:
    reminder = _owned_reminder(db, user_id, reminder_id)
    if reminder.status == "cancelled":
        return reminder
    if reminder.status == "completed":
        raise ReminderError(
            409,
            "reminder_completed",
            "A completed reminder cannot be cancelled.",
        )
    now = datetime.now(UTC)
    reminder.status = "cancelled"
    event = _event(
        reminder,
        event_type="reminder_cancelled",
        description=f"Reminder cancelled: {reminder.title}.",
        metadata={"cancelled_at": now.isoformat()},
        created_at=now,
    )
    if event is not None:
        db.add(event)
    _commit(db)
    return _owned_reminder(db, user_id, reminder_id)


def snooze_reminder(
    db: Session,
    user_id: int,
    reminder_id: int,
    snoozed_until: datetime,
) -> Reminder:
    reminder = _owned_reminder(db, user_id, reminder_id)
    if reminder.status != "pending":
        raise ReminderError(
            409,
            "reminder_not_pending",
            "Only pending reminders can be snoozed.",
        )
    now = datetime.now(UTC)
    if snoozed_until.utcoffset() != snoozed_until.astimezone(
        ZoneInfo(reminder.timezone)
    ).utcoffset():
        raise ReminderError(
            422,
            "timezone_offset_mismatch",
            "Snooze datetime offset must match the reminder timezone.",
        )
    new_snoozed_until = _utc(snoozed_until)
    if new_snoozed_until <= now:
        raise ReminderError(
            422,
            "invalid_snooze_time",
            "Snoozing requires a future date and time.",
        )
    if (
        reminder.snoozed_until is not None
        and new_snoozed_until == _utc(reminder.snoozed_until)
    ):
        return reminder
    old_schedule = _schedule_metadata(
        reminder.remind_at,
        reminder.timezone,
        reminder.snoozed_until,
    )
    reminder.snoozed_until = new_snoozed_until
    event = _event(
        reminder,
        event_type="reminder_rescheduled",
        description=f"Reminder snoozed until {new_snoozed_until.astimezone(ZoneInfo(reminder.timezone)).isoformat()}.",
        metadata={
            "previous_schedule": old_schedule,
            "new_schedule": _schedule_metadata(
                reminder.remind_at,
                reminder.timezone,
                reminder.snoozed_until,
            ),
            "action": "snoozed",
        },
        created_at=now,
    )
    if event is not None:
        db.add(event)
    try:
        _commit(db)
    except SQLAlchemyError:
        db.rollback()
        raise
    return _owned_reminder(db, user_id, reminder_id)


def restore_snoozed_reminder(
    db: Session,
    user_id: int,
    reminder_id: int,
) -> Reminder:
    reminder = _owned_reminder(db, user_id, reminder_id)
    if reminder.status != "pending":
        raise ReminderError(
            409,
            "reminder_not_pending",
            "Only pending reminders can be restored.",
        )
    if reminder.snoozed_until is None:
        return reminder
    now = datetime.now(UTC)
    old_schedule = _schedule_metadata(
        reminder.remind_at,
        reminder.timezone,
        reminder.snoozed_until,
    )
    reminder.snoozed_until = None
    event = _event(
        reminder,
        event_type="reminder_rescheduled",
        description="Reminder restored to its original scheduled time.",
        metadata={
            "previous_schedule": old_schedule,
            "new_schedule": _schedule_metadata(reminder.remind_at, reminder.timezone),
            "action": "restored",
        },
        created_at=now,
    )
    if event is not None:
        db.add(event)
    _commit(db)
    return _owned_reminder(db, user_id, reminder_id)


def list_due_notifications(
    db: Session,
    user_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Reminder], int, datetime]:
    now = datetime.now(UTC)
    due_expression = func.coalesce(Reminder.snoozed_until, Reminder.remind_at)
    filters = [
        Reminder.user_id == user_id,
        Reminder.status == "pending",
        due_expression <= now,
        or_(Reminder.application_id.is_(None), Job.is_archived.is_(False)),
    ]
    statement = (
        select(Reminder)
        .outerjoin(Application, Application.id == Reminder.application_id)
        .outerjoin(Job, Job.id == Application.job_id)
        .where(*filters)
    )
    total = db.scalar(
        select(func.count(Reminder.id))
        .outerjoin(Application, Application.id == Reminder.application_id)
        .outerjoin(Job, Job.id == Application.job_id)
        .where(*filters)
    ) or 0
    rows = db.scalars(
        statement.options(
            joinedload(Reminder.application).joinedload(Application.job)
        )
        .order_by(due_expression.asc(), Reminder.id.asc())
        .limit(limit)
        .offset(offset)
    ).unique()
    return list(rows), total, now

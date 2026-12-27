from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.reminders import (
    ReminderCreateRequest,
    ReminderListResponse,
    ReminderNotification,
    ReminderNotificationListResponse,
    ReminderResponse,
    ReminderSnoozeRequest,
    ReminderState,
    ReminderType,
    ReminderUpdateRequest,
)
from app.services.reminders import (
    ReminderError,
    cancel_reminder,
    complete_reminder,
    create_reminder,
    get_reminder,
    list_due_notifications,
    list_reminders,
    reminder_response,
    restore_snoozed_reminder,
    snooze_reminder,
    update_reminder,
)

router = APIRouter(prefix="/reminders", tags=["reminders"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]
ReminderOrder = Annotated[str, Query(pattern="^(asc|desc)$")]


def _raise_reminder_error(error: ReminderError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.post(
    "/",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
)
@router.post(
    "",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def post_reminder(
    payload: ReminderCreateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = create_reminder(db, user.id, payload)
        return ReminderResponse.model_validate(
            reminder_response(reminder)
        )
    except ReminderError as exc:
        _raise_reminder_error(exc)


@router.get("/", response_model=ReminderListResponse)
@router.get("", response_model=ReminderListResponse, include_in_schema=False)
def get_reminders(
    user: AuthenticatedUser,
    db: DatabaseSession,
    state: ReminderState = "all",
    reminder_type: ReminderType | None = None,
    application_id: Annotated[int | None, Query(gt=0)] = None,
    sort: ReminderOrder = "asc",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListResponse:
    try:
        reminders, total = list_reminders(
            db,
            user.id,
            state=state,
            reminder_type=reminder_type,
            application_id=application_id,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderListResponse(
        reminders=[
            ReminderResponse.model_validate(reminder_response(item))
            for item in reminders
        ],
        total=total,
    )


@router.get("/upcoming", response_model=ReminderListResponse)
def get_upcoming_reminders(
    user: AuthenticatedUser,
    db: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListResponse:
    reminders, total = list_reminders(
        db, user.id, state="upcoming", limit=limit, offset=offset
    )
    return ReminderListResponse(
        reminders=[
            ReminderResponse.model_validate(reminder_response(item))
            for item in reminders
        ],
        total=total,
    )


@router.get("/overdue", response_model=ReminderListResponse)
def get_overdue_reminders(
    user: AuthenticatedUser,
    db: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListResponse:
    reminders, total = list_reminders(
        db, user.id, state="overdue", limit=limit, offset=offset
    )
    return ReminderListResponse(
        reminders=[
            ReminderResponse.model_validate(reminder_response(item))
            for item in reminders
        ],
        total=total,
    )


@router.get("/notifications", response_model=ReminderNotificationListResponse)
def get_notifications(
    user: AuthenticatedUser,
    db: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderNotificationListResponse:
    reminders, total, surfaced_at = list_due_notifications(
        db,
        user.id,
        limit=limit,
        offset=offset,
    )
    notifications = [
        ReminderNotification(
            notification_id=f"reminder-{reminder.id}",
            reminder=ReminderResponse.model_validate(
                reminder_response(reminder, now=surfaced_at)
            ),
            message=f"Reminder due: {reminder.title}",
            surfaced_at=surfaced_at,
        )
        for reminder in reminders
    ]
    return ReminderNotificationListResponse(
        notifications=notifications,
        total=total,
    )


@router.get("/{reminder_id}", response_model=ReminderResponse)
def get_reminder_details(
    reminder_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = get_reminder(db, user.id, reminder_id)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.patch("/{reminder_id}", response_model=ReminderResponse)
def patch_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    payload: ReminderUpdateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = update_reminder(db, user.id, reminder_id, payload)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.post("/{reminder_id}/complete", response_model=ReminderResponse)
def post_complete_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = complete_reminder(db, user.id, reminder_id)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.post("/{reminder_id}/snooze", response_model=ReminderResponse)
def post_snooze_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    payload: ReminderSnoozeRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = snooze_reminder(
            db,
            user.id,
            reminder_id,
            payload.snoozed_until,
        )
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.post("/{reminder_id}/restore", response_model=ReminderResponse)
def post_restore_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = restore_snoozed_reminder(db, user.id, reminder_id)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.post("/{reminder_id}/cancel", response_model=ReminderResponse)
def post_cancel_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ReminderResponse:
    try:
        reminder = cancel_reminder(db, user.id, reminder_id)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return ReminderResponse.model_validate(reminder_response(reminder))


@router.delete("/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reminder(
    reminder_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> Response:
    try:
        cancel_reminder(db, user.id, reminder_id)
    except ReminderError as exc:
        _raise_reminder_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

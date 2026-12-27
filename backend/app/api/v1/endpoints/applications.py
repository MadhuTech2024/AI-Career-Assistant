from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.jobs import (
    ApplicationDeleteResponse,
    ApplicationListResponse,
    ApplicationStatusHistoryListResponse,
    ApplicationStatus,
)
from app.schemas.activity import (
    ActivityEventType,
    ApplicationActivityTimelineResponse,
    ApplicationActivityTimelineItem,
)
from app.schemas.interviews import InterviewListResponse
from app.schemas.reminders import (
    ReminderListResponse,
    ReminderResponse,
    ReminderState,
)
from app.services.jobs import (
    JobError,
    count_applications,
    delete_application_tracker,
    list_application_activity,
    list_application_status_history,
    list_applications,
)
from app.services.interviews import InterviewError, list_interviews
from app.services.reminders import (
    ReminderError,
    list_reminders,
    reminder_response,
)

router = APIRouter(prefix="/applications", tags=["applications"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


@router.get("/", response_model=ApplicationListResponse)
@router.get("", response_model=ApplicationListResponse, include_in_schema=False)
def read_applications(
    user: AuthenticatedUser,
    db: DatabaseSession,
    application_status: Annotated[
        ApplicationStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApplicationListResponse:
    applications = list_applications(
        db,
        user.id,
        application_status,
        limit=limit,
        offset=offset,
    )
    return ApplicationListResponse(
        applications=applications,
        total=count_applications(db, user.id, application_status),
    )


@router.delete(
    "/{application_id}",
    response_model=ApplicationDeleteResponse,
)
def delete_application(
    application_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ApplicationDeleteResponse:
    try:
        delete_application_tracker(db, user.id, application_id)
    except JobError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return ApplicationDeleteResponse(
        message="Application tracker entry deleted; the saved job was retained."
    )


@router.get(
    "/{application_id}/status-history",
    response_model=ApplicationStatusHistoryListResponse,
)
def read_application_status_history(
    application_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ApplicationStatusHistoryListResponse:
    try:
        history = list_application_status_history(
            db,
            user.id,
            application_id,
        )
    except JobError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return ApplicationStatusHistoryListResponse(
        history=history,
        total=len(history),
    )


@router.get(
    "/{application_id}/activity",
    response_model=ApplicationActivityTimelineResponse,
)
def read_application_activity(
    application_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
    event_type: ActivityEventType | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApplicationActivityTimelineResponse:
    if since is not None and since.utcoffset() is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_activity_date",
                "message": "Activity date filters must include a timezone offset.",
            },
        )
    if until is not None and until.utcoffset() is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_activity_date",
                "message": "Activity date filters must include a timezone offset.",
            },
        )
    if since is not None and until is not None and since >= until:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_activity_range",
                "message": "The until filter must be later than since.",
            },
        )
    try:
        application, activities, total = list_application_activity(
            db,
            user.id,
            application_id,
            event_type=event_type,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )
    except JobError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return ApplicationActivityTimelineResponse(
        activities=[
            ApplicationActivityTimelineItem.from_record(activity, application)
            for activity in activities
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{application_id}/interviews/",
    response_model=InterviewListResponse,
)
@router.get(
    "/{application_id}/interviews",
    response_model=InterviewListResponse,
    include_in_schema=False,
)
def read_application_interviews(
    application_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewListResponse:
    try:
        interviews, total = list_interviews(
            db,
            user.id,
            application_id=application_id,
        )
    except InterviewError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return InterviewListResponse(interviews=interviews, total=total)


@router.get(
    "/{application_id}/reminders/",
    response_model=ReminderListResponse,
)
@router.get(
    "/{application_id}/reminders",
    response_model=ReminderListResponse,
    include_in_schema=False,
)
def read_application_reminders(
    application_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
    reminder_state: Annotated[ReminderState, Query(alias="state")] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListResponse:
    try:
        reminders, total = list_reminders(
            db,
            user.id,
            state=reminder_state,
            application_id=application_id,
            limit=limit,
            offset=offset,
        )
    except ReminderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return ReminderListResponse(
        reminders=[
            ReminderResponse.model_validate(reminder_response(item))
            for item in reminders
        ],
        total=total,
    )

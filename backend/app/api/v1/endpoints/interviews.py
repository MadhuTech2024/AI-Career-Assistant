from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.interviews import (
    InterviewCreateRequest,
    InterviewListResponse,
    InterviewRescheduleRequest,
    InterviewResponse,
    InterviewSortOrder,
    InterviewStatus,
    InterviewType,
    InterviewUpdateRequest,
)
from app.services.interviews import (
    InterviewError,
    cancel_interview,
    complete_interview,
    create_interview,
    get_interview,
    list_interviews,
    reschedule_interview,
    update_interview,
)

router = APIRouter(prefix="/interviews", tags=["interviews"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _raise_interview_error(error: InterviewError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.post(
    "/",
    response_model=InterviewResponse,
    status_code=status.HTTP_201_CREATED,
)
@router.post(
    "",
    response_model=InterviewResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def schedule_interview(
    payload: InterviewCreateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return create_interview(db, user.id, payload)
    except InterviewError as exc:
        _raise_interview_error(exc)


@router.get("/", response_model=InterviewListResponse)
@router.get("", response_model=InterviewListResponse, include_in_schema=False)
def read_interviews(
    user: AuthenticatedUser,
    db: DatabaseSession,
    interview_status: Annotated[
        InterviewStatus | None,
        Query(alias="status"),
    ] = None,
    interview_type: Annotated[InterviewType | None, Query()] = None,
    application_id: Annotated[int | None, Query(gt=0)] = None,
    sort: Annotated[InterviewSortOrder, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InterviewListResponse:
    interviews, total = list_interviews(
        db,
        user.id,
        status=interview_status,
        interview_type=interview_type,
        application_id=application_id,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return InterviewListResponse(interviews=interviews, total=total)


@router.get("/{interview_id}", response_model=InterviewResponse)
def read_interview(
    interview_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return get_interview(db, user.id, interview_id)
    except InterviewError as exc:
        _raise_interview_error(exc)


@router.patch("/{interview_id}", response_model=InterviewResponse)
def edit_interview(
    interview_id: Annotated[int, Path(ge=1)],
    payload: InterviewUpdateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return update_interview(db, user.id, interview_id, payload)
    except InterviewError as exc:
        _raise_interview_error(exc)


@router.post(
    "/{interview_id}/reschedule",
    response_model=InterviewResponse,
)
def move_interview(
    interview_id: Annotated[int, Path(ge=1)],
    payload: InterviewRescheduleRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return reschedule_interview(db, user.id, interview_id, payload)
    except InterviewError as exc:
        _raise_interview_error(exc)


@router.post("/{interview_id}/complete", response_model=InterviewResponse)
def mark_interview_complete(
    interview_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return complete_interview(db, user.id, interview_id)
    except InterviewError as exc:
        _raise_interview_error(exc)


@router.post("/{interview_id}/cancel", response_model=InterviewResponse)
def mark_interview_cancelled(
    interview_id: Annotated[int, Path(ge=1)],
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> InterviewResponse:
    try:
        return cancel_interview(db, user.id, interview_id)
    except InterviewError as exc:
        _raise_interview_error(exc)

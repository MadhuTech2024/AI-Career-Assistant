from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.automation.automation_service import (
    AutomationNotFoundError,
    AutomationServiceError,
    automation_history,
    discover_jobs,
)
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.automation import (
    AutomationHistoryResponse,
    AutomationRunResponse,
    AutomationSearchRequest,
    AutomationSummary,
)

router = APIRouter(prefix="/automation", tags=["automation"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _read_owned_run(
    db: Session,
    user_id: int,
    automation_id: UUID,
) -> AutomationRunResponse:
    try:
        return automation_history.get(user_id, automation_id, db=db)
    except AutomationNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "automation_not_found",
                "message": "Automation run not found.",
            },
        ) from exc


@router.post("/discover", response_model=AutomationRunResponse)
def run_job_discovery(
    payload: AutomationSearchRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> AutomationRunResponse:
    settings = get_settings()
    if payload.max_results > settings.automation_max_results:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "max_results_exceeded",
                "message": (
                    "max_results exceeds the configured automation limit."
                ),
            },
        )
    try:
        return discover_jobs(db, user.id, payload, settings)
    except AutomationServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("/status/{automation_id}", response_model=AutomationSummary)
def read_automation_status(
    automation_id: UUID,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> AutomationSummary:
    run = _read_owned_run(db, user.id, automation_id)
    return AutomationSummary.model_validate(
        run.model_dump(exclude={"results"})
    )


@router.get("/history", response_model=AutomationHistoryResponse)
def read_automation_history(
    user: AuthenticatedUser,
    db: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> AutomationHistoryResponse:
    history = automation_history.history(user.id, db=db, limit=limit)
    return AutomationHistoryResponse(
        automations=history,
        total=automation_history.count(user.id, db=db),
    )


@router.get("/results/{automation_id}", response_model=AutomationRunResponse)
def read_automation_results(
    automation_id: UUID,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> AutomationRunResponse:
    return _read_owned_run(db, user.id, automation_id)

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import Job, User
from app.schemas.job_discovery import (
    DiscoveredJobSaveRequest,
    JobDiscoveryStatusResponse,
    JobSearchRequest,
    JobSearchResponse,
    SavedJobUpdateRequest,
)
from app.schemas.job_match import JobMatchRequest, JobMatchResponse
from app.schemas.jobs import JobDeleteResponse, JobListResponse, JobResponse
from app.services.job_discovery import (
    JobDiscoveryError,
    get_discovery_status,
    list_discovery_saved_jobs,
    save_discovered_job,
    search_rate_limiter,
    search_jobs,
)
from app.services.jobs import (
    JobError,
    delete_saved_job,
    get_saved_job,
    update_saved_job_metadata,
)

router = APIRouter(prefix="/job-discovery", tags=["job discovery"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _job_response(job: Job, application_status: str | None) -> JobResponse:
    return JobResponse(
        id=job.id,
        title=job.title,
        company=job.company,
        location=job.location,
        description=job.description,
        job_url=job.job_url,
        apply_url=job.apply_url,
        provider=job.provider,
        external_job_id=job.external_job_id,
        source_type=job.source_type,
        sources=job.sources,
        fetched_at=job.fetched_at,
        posted_at=job.posted_at,
        application_deadline=job.application_deadline,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        work_mode=job.work_mode,
        department=job.department,
        team=job.team,
        skills=job.skills,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_period=job.salary_period,
        notes=job.notes,
        is_archived=job.is_archived,
        has_application=application_status is not None,
        created_at=job.created_at,
        application_status=application_status or "Saved",
    )


def _raise_service_error(error: JobDiscoveryError | JobError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.get("/providers", response_model=JobDiscoveryStatusResponse)
@router.get("/status", response_model=JobDiscoveryStatusResponse)
def read_provider_status(
    _user: AuthenticatedUser,
) -> JobDiscoveryStatusResponse:
    del _user
    settings = get_settings()
    return JobDiscoveryStatusResponse(
        enabled=settings.job_discovery_enabled,
        providers=get_discovery_status(settings),
        checked_at=datetime.now(UTC),
    )


@router.post("/search", response_model=JobSearchResponse)
async def search_public_jobs(
    payload: JobSearchRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobSearchResponse:
    settings = get_settings()
    if "page_size" not in payload.model_fields_set:
        payload = payload.model_copy(
            update={"page_size": settings.job_discovery_default_page_size}
        )
    if payload.page_size > settings.job_discovery_max_page_size:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "page_size_exceeded",
                "message": "page_size exceeds the configured discovery limit.",
            },
        )
    if not search_rate_limiter.reserve(user.id):
        raise HTTPException(
            status_code=429,
            detail={
                "code": "search_rate_limited",
                "message": "Too many searches. Please wait before searching again.",
            },
            headers={"Retry-After": "60"},
        )
    try:
        return await search_jobs(db, user.id, payload, settings)
    except JobDiscoveryError as exc:
        _raise_service_error(exc)


@router.get("/saved", response_model=JobListResponse)
def list_saved_discovery_jobs(
    user: AuthenticatedUser,
    db: DatabaseSession,
    archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobListResponse:
    jobs, total = list_discovery_saved_jobs(
        db,
        user.id,
        archived=archived,
        limit=limit,
        offset=offset,
    )
    return JobListResponse(
        jobs=[_job_response(job, application_status) for job, application_status in jobs],
        total=total,
    )


@router.post(
    "/save",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_job(
    payload: DiscoveredJobSaveRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    try:
        job, application = save_discovered_job(db, user, payload)
    except JobDiscoveryError as exc:
        _raise_service_error(exc)
    return _job_response(job, application.status if application else None)


@router.delete("/saved/{job_id}", response_model=JobDeleteResponse)
def unsave_job(
    job_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobDeleteResponse:
    try:
        delete_saved_job(db, user.id, job_id)
    except JobError as exc:
        _raise_service_error(exc)
    return JobDeleteResponse(message="Saved job deleted.")


@router.patch("/saved/{job_id}", response_model=JobResponse)
def update_saved_job(
    job_id: int,
    payload: SavedJobUpdateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    try:
        job, application = update_saved_job_metadata(
            db,
            user.id,
            job_id,
            payload.model_dump(exclude_unset=True),
        )
    except JobError as exc:
        _raise_service_error(exc)
    return _job_response(job, application.status if application else None)


@router.get("/{job_id}", response_model=JobResponse)
def read_discovery_job(
    job_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    try:
        job, application = get_saved_job(db, user.id, job_id)
    except JobError as exc:
        _raise_service_error(exc)
    return _job_response(job, application.status if application else None)


@router.post("/{job_id}/match", response_model=JobMatchResponse)
def match_saved_discovery_job(
    job_id: int,
    payload: JobMatchRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobMatchResponse:
    from app.api.v1.endpoints.jobs import match_job_to_resume

    return match_job_to_resume(job_id, payload, user, db)

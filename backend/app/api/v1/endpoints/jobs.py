from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import Job, User
from app.schemas.job_match import JobMatchRequest, JobMatchResponse
from app.schemas.jobs import (
    ApplicationStatus,
    ApplicationStatusUpdate,
    JobCreateRequest,
    JobDeleteResponse,
    JobListResponse,
    JobResponse,
)
from app.services.gemini import GeminiAnalysisError, analyze_job_match
from app.services.jobs import (
    JobError,
    calculate_match_score,
    create_saved_job,
    delete_saved_job,
    get_saved_job,
    list_saved_jobs,
    update_application_status,
)
from app.services.resumes import ResumeUploadError, get_user_resume

router = APIRouter(prefix="/jobs", tags=["jobs"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _raise_job_error(error: JobError | ResumeUploadError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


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


@router.post(
    "/",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
)
@router.post(
    "",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def create_job(
    payload: JobCreateRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    job, application = create_saved_job(db, user, payload)
    return _job_response(job, application.status)


@router.get("/", response_model=JobListResponse)
@router.get("", response_model=JobListResponse, include_in_schema=False)
def read_jobs(
    user: AuthenticatedUser,
    db: DatabaseSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    title: Annotated[str | None, Query(max_length=255)] = None,
    company: Annotated[str | None, Query(max_length=255)] = None,
    location: Annotated[str | None, Query(max_length=255)] = None,
    keywords: Annotated[str | None, Query(max_length=200)] = None,
    application_status: Annotated[
        ApplicationStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobListResponse:
    jobs, total = list_saved_jobs(
        db,
        user.id,
        q=q,
        title=title,
        company=company,
        location=location,
        keywords=keywords,
        status=application_status,
        limit=limit,
        offset=offset,
    )
    return JobListResponse(
        jobs=[_job_response(job, job_status) for job, job_status in jobs],
        total=total,
    )


@router.get("/{job_id}", response_model=JobResponse)
def read_job(
    job_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    try:
        job, application = get_saved_job(db, user.id, job_id)
    except JobError as exc:
        _raise_job_error(exc)
    return _job_response(job, application.status if application else None)


@router.delete("/{job_id}", response_model=JobDeleteResponse)
def delete_job(
    job_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobDeleteResponse:
    try:
        delete_saved_job(db, user.id, job_id)
    except JobError as exc:
        _raise_job_error(exc)
    return JobDeleteResponse(message="Saved job deleted.")


@router.patch("/{job_id}/status", response_model=JobResponse)
def change_job_status(
    job_id: int,
    payload: ApplicationStatusUpdate,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobResponse:
    try:
        application = update_application_status(
            db,
            user.id,
            job_id,
            payload.status,
            notes=payload.notes,
        )
    except JobError as exc:
        _raise_job_error(exc)
    return _job_response(application.job, application.status)


@router.post("/{job_id}/match", response_model=JobMatchResponse)
def match_job_to_resume(
    job_id: int,
    payload: JobMatchRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> JobMatchResponse:
    try:
        job, _ = get_saved_job(db, user.id, job_id)
    except JobError as exc:
        _raise_job_error(exc)

    try:
        _, extracted = get_user_resume(
            db,
            user.id,
            payload.resume_id,
            get_settings(),
        )
    except ResumeUploadError as exc:
        _raise_job_error(exc)
    if extracted.status != "extracted":
        raise HTTPException(
            status_code=422,
            detail={
                "code": "empty_resume_text",
                "message": "This resume has no extractable text to match.",
            },
        )

    try:
        assessment = analyze_job_match(
            extracted.text,
            job.description,
            get_settings(),
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    return JobMatchResponse(
        **assessment.model_dump(),
        job_id=job.id,
        resume_id=payload.resume_id,
        match_score=calculate_match_score(assessment),
        score_method=(
            "70% required-skill coverage + 30% experience relevance; "
            "both inputs are rated from 0 to 100 and rounded to the nearest integer."
        ),
    )

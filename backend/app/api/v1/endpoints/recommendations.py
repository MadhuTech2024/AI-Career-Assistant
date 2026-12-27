from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.recommendations import (
    DeterministicRecommendationsResponse,
    JobRecommendationsResponse,
    RefreshMatchesRequest,
    RefreshMatchesResponse,
    ResumeMatchStatusResponse,
)
from app.services.gemini import GeminiAnalysisError
from app.services.recommendations import build_job_recommendations
from app.services.resume_matcher import (
    get_resume_match_status,
    list_deterministic_recommendations,
    run_deterministic_matching_for_resume,
)
from app.services.resumes import ResumeUploadError, get_primary_resume

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


@router.get("/", response_model=JobRecommendationsResponse)
@router.get("", response_model=JobRecommendationsResponse, include_in_schema=False)
def read_recommendations(
    user: AuthenticatedUser,
    db: DatabaseSession,
    resume_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobRecommendationsResponse:
    try:
        return build_job_recommendations(
            db,
            user.id,
            get_settings(),
            resume_id=resume_id,
            limit=limit,
            offset=offset,
        )
    except ResumeUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except GeminiAnalysisError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("/matched", response_model=DeterministicRecommendationsResponse)
def read_deterministic_recommendations(
    user: AuthenticatedUser,
    db: DatabaseSession,
    resume_id: Annotated[int | None, Query(gt=0)] = None,
    min_score: Annotated[int, Query(ge=0, le=100)] = 0,
    role: Annotated[str | None, Query(max_length=120)] = None,
    location: Annotated[str | None, Query(max_length=120)] = None,
    experience: Annotated[str | None, Query(max_length=60)] = None,
    employment_type: Annotated[str | None, Query(max_length=40)] = None,
    skill: Annotated[str | None, Query(max_length=80)] = None,
    sort: Literal["match_score", "alphabetical", "newest"] = "match_score",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeterministicRecommendationsResponse:
    try:
        result = list_deterministic_recommendations(
            db,
            user.id,
            get_settings(),
            resume_id=resume_id,
            min_score=min_score,
            role=role,
            location=location,
            experience=experience,
            employment_type=employment_type,
            skill=skill,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        return DeterministicRecommendationsResponse.model_validate(result)
    except ResumeUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("/status", response_model=ResumeMatchStatusResponse)
def read_matching_status(
    user: AuthenticatedUser,
    db: DatabaseSession,
    resume_id: Annotated[int | None, Query(gt=0)] = None,
) -> ResumeMatchStatusResponse:
    try:
        status_data = get_resume_match_status(
            db,
            user.id,
            get_settings(),
            resume_id=resume_id,
        )
        return ResumeMatchStatusResponse.model_validate(status_data)
    except ResumeUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("/refresh", response_model=RefreshMatchesResponse)
def refresh_deterministic_matches(
    user: AuthenticatedUser,
    db: DatabaseSession,
    payload: RefreshMatchesRequest | None = None,
) -> RefreshMatchesResponse:
    settings = get_settings()
    target_resume_id = payload.resume_id if payload else None
    extra_skills = payload.extra_skills if payload else []
    if target_resume_id is None:
        primary = get_primary_resume(db, user.id)
        if primary is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "resume_not_found",
                    "message": "Upload a resume before refreshing job matches.",
                },
            )
        target_resume_id = primary.id
    try:
        result = run_deterministic_matching_for_resume(
            db,
            user.id,
            target_resume_id,
            settings,
            extra_skills=extra_skills,
        )
        return RefreshMatchesResponse(
            resume_id=result["resume_id"],
            status=result["status"],
            matched_count=result["matched_count"],
            matched_at=result["matched_at"],
            error=result["error"],
            persisted=result["persisted"],
            extracted_profile=result["profile"],
        )
    except ResumeUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

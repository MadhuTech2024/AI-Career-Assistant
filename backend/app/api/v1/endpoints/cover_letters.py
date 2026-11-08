from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.cover_letters import (
    CoverLetterGenerationRequest,
    CoverLetterGenerationResponse,
)
from app.services.gemini import GeminiAnalysisError, generate_cover_letter
from app.services.jobs import JobError, get_saved_job
from app.services.resumes import (
    ResumeUploadError,
    get_user_resume_for_analysis,
)

router = APIRouter(prefix="/cover-letters", tags=["cover letters"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


@router.post(
    "/generate",
    response_model=CoverLetterGenerationResponse,
)
def generate_cover_letter_for_job(
    payload: CoverLetterGenerationRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> CoverLetterGenerationResponse:
    settings = get_settings()
    try:
        _, extraction = get_user_resume_for_analysis(
            db,
            user.id,
            payload.resume_id,
            settings,
        )
    except ResumeUploadError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    try:
        job, _ = get_saved_job(db, user.id, payload.job_id)
    except JobError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    try:
        generated = generate_cover_letter(
            extraction.text,
            job.title,
            job.company,
            job.description,
            settings,
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    return CoverLetterGenerationResponse(
        cover_letter=generated.cover_letter,
        job_title=job.title,
        company=job.company,
    )

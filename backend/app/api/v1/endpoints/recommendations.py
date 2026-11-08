from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.recommendations import JobRecommendationsResponse
from app.services.gemini import GeminiAnalysisError
from app.services.recommendations import build_job_recommendations
from app.services.resumes import ResumeUploadError

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


@router.get("/", response_model=JobRecommendationsResponse)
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

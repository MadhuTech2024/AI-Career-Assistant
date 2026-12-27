from typing import Annotated, NoReturn
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.resume_analysis import (
    ResumeAnalysis,
    ResumeAnalysisHistoryItem,
    ResumeAnalysisHistoryResponse,
    ResumeAnalysisResponse,
    ResumeTechnicalSkillsUpdate,
)
from app.schemas.resumes import (
    ResumeDeleteResponse,
    ResumeDetailResponse,
    ResumeListResponse,
    ResumePrimaryResponse,
    ResumeResponse,
    ResumeAnalysisSummary,
)
from app.services.gemini import GeminiAnalysisError, analyze_resume_text
from app.services.resume_matcher import trigger_background_resume_match
from app.services.resumes import (
    ResumeUploadError,
    create_resume,
    delete_user_resume,
    get_user_resume,
    get_user_resume_file,
    get_user_resume_for_analysis,
    get_latest_resume_analyses,
    list_user_resume_analyses,
    list_user_resumes,
    save_resume_analysis,
    set_primary_resume,
    update_resume_technical_skills,
)

router = APIRouter(prefix="/resumes", tags=["resumes"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _raise_upload_error(error: ResumeUploadError) -> NoReturn:
    raise HTTPException(
        status_code=error.status_code,
        detail={"code": error.code, "message": error.message},
    ) from error


def _upload(
    file: UploadFile,
    user: User,
    db: Session,
    *,
    version_of_resume_id: int | None = None,
) -> ResumeDetailResponse:
    settings = get_settings()
    chunks: list[bytes] = []
    total_size = 0
    while chunk := file.file.read(
        min(64 * 1024, settings.max_resume_upload_size_bytes + 1 - total_size)
    ):
        total_size += len(chunk)
        if total_size > settings.max_resume_upload_size_bytes:
            raise ResumeUploadError(
                413,
                "file_too_large",
                "The uploaded file exceeds the configured size limit.",
            )
        chunks.append(chunk)

    resume, extraction = create_resume(
        db=db,
        user=user,
        settings=settings,
        filename=file.filename,
        content_type=file.content_type,
        data=b"".join(chunks),
        version_of_resume_id=version_of_resume_id,
    )
    return ResumeDetailResponse(
        id=resume.id,
        file_name=resume.file_name,
        file_size_bytes=resume.file_size_bytes,
        uploaded_at=resume.uploaded_at,
        version_group_id=resume.version_group_id,
        version_number=resume.version_number,
        is_primary=resume.is_primary,
        extracted_text=extraction.text,
        extraction_status=extraction.status,
        extraction_message=extraction.message,
    )


@router.post(
    "/upload",
    response_model=ResumeDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_resume(
    user: AuthenticatedUser,
    db: DatabaseSession,
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
) -> ResumeDetailResponse:
    try:
        result = _upload(file, user, db)
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    if result.extraction_status == "extracted":
        background_tasks.add_task(
            trigger_background_resume_match,
            user.id,
            result.id,
        )
    return result


@router.post(
    "/{resume_id}/versions",
    response_model=ResumeDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_resume_version(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
) -> ResumeDetailResponse:
    try:
        result = _upload(file, user, db, version_of_resume_id=resume_id)
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    if result.extraction_status == "extracted":
        background_tasks.add_task(
            trigger_background_resume_match,
            user.id,
            result.id,
        )
    return result


@router.get("/", response_model=ResumeListResponse)
@router.get("", response_model=ResumeListResponse, include_in_schema=False)
def list_resumes(
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeListResponse:
    resumes = list_user_resumes(db, user.id)
    latest_analyses = get_latest_resume_analyses(
        db,
        user.id,
        [resume.id for resume in resumes],
    )
    results = []
    for resume in resumes:
        latest = latest_analyses.get(resume.id)
        summary = None
        if latest is not None:
            analysis = ResumeAnalysis.model_validate(latest.analysis_json)
            summary = ResumeAnalysisSummary(
                id=latest.id,
                created_at=latest.created_at,
                overall_score=analysis.overall_score,
                ats_compatibility=analysis.ats_compatibility,
            )
        results.append(
            ResumeResponse.model_validate(resume).model_copy(
                update={"latest_analysis": summary}
            )
        )
    return ResumeListResponse(resumes=results)


@router.get("/{resume_id}", response_model=ResumeDetailResponse)
def read_resume(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeDetailResponse:
    try:
        resume, extraction = get_user_resume(
            db,
            user.id,
            resume_id,
            get_settings(),
        )
    except ResumeUploadError as exc:
        _raise_upload_error(exc)

    return ResumeDetailResponse(
        id=resume.id,
        file_name=resume.file_name,
        file_size_bytes=resume.file_size_bytes,
        uploaded_at=resume.uploaded_at,
        version_group_id=resume.version_group_id,
        version_number=resume.version_number,
        is_primary=resume.is_primary,
        extracted_text=extraction.text,
        extraction_status=extraction.status,
        extraction_message=extraction.message,
    )


@router.put(
    "/{resume_id}/primary",
    response_model=ResumePrimaryResponse,
)
def mark_primary_resume(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
    background_tasks: BackgroundTasks,
) -> ResumePrimaryResponse:
    try:
        resume = set_primary_resume(db, user.id, resume_id)
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    background_tasks.add_task(
        trigger_background_resume_match,
        user.id,
        resume.id,
    )
    return ResumePrimaryResponse(
        message="Primary resume updated.",
        resume_id=resume.id,
    )



@router.get("/{resume_id}/file", response_class=Response)
def read_resume_file(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
    download: Annotated[bool, Query()] = False,
) -> Response:
    try:
        resume, data = get_user_resume_file(
            db,
            user.id,
            resume_id,
            get_settings(),
        )
    except ResumeUploadError as exc:
        _raise_upload_error(exc)

    disposition = "attachment" if download else "inline"

    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": (
                f"{disposition}; filename*=UTF-8''{quote(resume.file_name, safe='')}"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )

@router.get(
    "/{resume_id}/analyses",
    response_model=ResumeAnalysisHistoryResponse,
)
def read_resume_analysis_history(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeAnalysisHistoryResponse:
    try:
        records = list_user_resume_analyses(db, user.id, resume_id)
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    return ResumeAnalysisHistoryResponse(
        analyses=[
            ResumeAnalysisHistoryItem(
                id=record.id,
                resume_id=resume.id,
                file_name=resume.file_name,
                version_number=resume.version_number,
                created_at=record.created_at,
                analysis=ResumeAnalysis.model_validate(record.analysis_json),
            )
            for resume, record in records
        ]
    )


@router.patch(
    "/{resume_id}/skills",
    response_model=ResumeAnalysisResponse,
)
def update_resume_skills(
    resume_id: int,
    payload: ResumeTechnicalSkillsUpdate,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeAnalysisResponse:
    try:
        analysis = update_resume_technical_skills(
            db,
            user.id,
            resume_id,
            payload.technical_skills,
        )
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    return ResumeAnalysisResponse(resume_id=resume_id, analysis=analysis)


@router.delete("/{resume_id}", response_model=ResumeDeleteResponse)
def delete_resume(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeDeleteResponse:
    try:
        delete_user_resume(db, user.id, resume_id, get_settings())
    except ResumeUploadError as exc:
        _raise_upload_error(exc)
    return ResumeDeleteResponse(message="Resume deleted.")


@router.post(
    "/{resume_id}/analyze",
    response_model=ResumeAnalysisResponse,
)
def analyze_owned_resume(
    resume_id: int,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> ResumeAnalysisResponse:
    settings = get_settings()
    try:
        resume, extraction = get_user_resume_for_analysis(
            db,
            user.id,
            resume_id,
            settings,
        )
    except ResumeUploadError as exc:
        _raise_upload_error(exc)

    try:
        analysis = ResumeAnalysis.model_validate(
            analyze_resume_text(extraction.text, settings)
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    save_resume_analysis(db, resume.id, analysis)
    return ResumeAnalysisResponse(resume_id=resume.id, analysis=analysis)

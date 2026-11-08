import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Resume, ResumeAnalysisRecord, User
from app.schemas.resume_analysis import ResumeAnalysis

logger = logging.getLogger(__name__)
PDF_SIGNATURE = b"%PDF-"


class ResumeUploadError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class PdfTextResult:
    text: str
    status: str
    message: str | None = None


def _safe_original_filename(filename: str | None) -> str:
    original_name = re.sub(r"[\x00-\x1f\x7f]", "", filename or "").strip()
    if not original_name or len(original_name) > 255:
        raise ResumeUploadError(
            400,
            "invalid_filename",
            "The uploaded file must have a valid filename of at most 255 characters.",
        )
    return original_name


def validate_upload_metadata(filename: str | None, content_type: str | None) -> str:
    safe_filename = _safe_original_filename(filename)
    if Path(safe_filename.replace("\\", "/")).suffix.lower() != ".pdf":
        raise ResumeUploadError(
            415,
            "unsupported_file_type",
            "Only PDF files are accepted.",
        )
    if (content_type or "").lower() != "application/pdf":
        raise ResumeUploadError(
            415,
            "unsupported_media_type",
            "The uploaded file must use the application/pdf media type.",
        )
    return safe_filename


def validate_pdf_signature(data: bytes) -> None:
    if not data.startswith(PDF_SIGNATURE):
        raise ResumeUploadError(
            415,
            "invalid_pdf_signature",
            "The uploaded file does not have a valid PDF signature.",
        )


def extract_pdf_text(data: bytes) -> PdfTextResult:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
        with document:
            if document.is_encrypted:
                raise ResumeUploadError(
                    422,
                    "encrypted_pdf",
                    "Encrypted PDFs are not supported. Remove the password and try again.",
                )
            text = "\n".join(page.get_text("text") for page in document).strip()
    except ResumeUploadError:
        raise
    except (
        pymupdf.FileDataError,
        pymupdf.EmptyFileError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise ResumeUploadError(
            422,
            "invalid_pdf",
            "The PDF is corrupted or could not be read.",
        ) from exc

    if not text:
        return PdfTextResult(
            text="",
            status="no_extractable_text",
            message=(
                "No selectable text was found. Scanned-image PDFs are not "
                "processed with OCR."
            ),
        )
    return PdfTextResult(text=text, status="extracted")


def _resolve_stored_file(storage_root: Path, stored_name: str) -> Path:
    root = storage_root.resolve()
    path = (root / stored_name).resolve()
    if path.parent != root or path.name != stored_name:
        raise ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        )
    return path


def create_resume(
    db: Session,
    user: User,
    settings: Settings,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    version_of_resume_id: int | None = None,
) -> tuple[Resume, PdfTextResult]:
    safe_filename = validate_upload_metadata(filename, content_type)
    if len(data) > settings.max_resume_upload_size_bytes:
        raise ResumeUploadError(
            413,
            "file_too_large",
            "The uploaded file exceeds the configured size limit.",
        )
    validate_pdf_signature(data)
    extraction = extract_pdf_text(data)

    storage_root = settings.resume_upload_dir.resolve()
    storage_root.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    destination = _resolve_stored_file(storage_root, stored_name)
    try:
        version_of = None
        if version_of_resume_id is not None:
            version_of = db.scalar(
                select(Resume).where(
                    Resume.id == version_of_resume_id,
                    Resume.user_id == user.id,
                )
            )
            if version_of is None:
                raise ResumeUploadError(
                    404,
                    "resume_not_found",
                    "Resume not found.",
                )
            version_group_id = version_of.version_group_id
            version_number = (
                db.scalar(
                    select(func.max(Resume.version_number)).where(
                        Resume.user_id == user.id,
                        Resume.version_group_id == version_group_id,
                    )
                )
                or version_of.version_number
            ) + 1
            is_primary = version_of.is_primary
        else:
            version_group_id = uuid.uuid4().hex
            version_number = 1
            is_primary = (
                db.scalar(
                    select(Resume.id).where(
                        Resume.user_id == user.id,
                        Resume.is_primary.is_(True),
                    ).limit(1)
                )
                is None
            )

        with destination.open("xb") as file:
            file.write(data)
        resume = Resume(
            user_id=user.id,
            file_name=safe_filename,
            file_path=stored_name,
            file_size_bytes=len(data),
            version_group_id=version_group_id,
            version_number=version_number,
            is_primary=is_primary,
        )
        if version_of is not None and version_of.is_primary:
            version_of.is_primary = False
        db.add(resume)
        db.commit()
        db.refresh(resume)
    except Exception:
        db.rollback()
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            logger.error("Could not remove incomplete resume upload.")
        raise
    return resume, extraction


def list_user_resumes(db: Session, user_id: int) -> list[Resume]:
    return list(
        db.scalars(
            select(Resume)
            .where(Resume.user_id == user_id)
            .order_by(Resume.uploaded_at.desc(), Resume.id.desc())
        )
    )


def get_user_resume(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
) -> tuple[Resume, PdfTextResult]:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    path = _resolve_stored_file(settings.resume_upload_dir, resume.file_path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        ) from exc
    return resume, extract_pdf_text(data)


def get_primary_resume(db: Session, user_id: int) -> Resume | None:
    primary = db.scalar(
        select(Resume).where(
            Resume.user_id == user_id,
            Resume.is_primary.is_(True),
        )
    )
    if primary is not None:
        return primary
    resumes = list_user_resumes(db, user_id)
    return resumes[0] if resumes else None


def set_primary_resume(db: Session, user_id: int, resume_id: int) -> Resume:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")
    if resume.is_primary:
        return resume

    db.query(Resume).filter(
        Resume.user_id == user_id,
        Resume.is_primary.is_(True),
    ).update({Resume.is_primary: False}, synchronize_session="fetch")
    resume.is_primary = True
    db.commit()
    db.refresh(resume)
    return resume


def get_latest_resume_analyses(
    db: Session,
    user_id: int,
    resume_ids: list[int],
) -> dict[int, ResumeAnalysisRecord]:
    if not resume_ids:
        return {}
    ranked = (
        select(
            ResumeAnalysisRecord.id.label("analysis_id"),
            func.row_number()
            .over(
                partition_by=ResumeAnalysisRecord.resume_id,
                order_by=(
                    ResumeAnalysisRecord.created_at.desc(),
                    ResumeAnalysisRecord.id.desc(),
                ),
            )
            .label("row_number"),
        )
        .join(Resume, Resume.id == ResumeAnalysisRecord.resume_id)
        .where(
            Resume.user_id == user_id,
            Resume.id.in_(resume_ids),
        )
        .subquery()
    )
    records = db.scalars(
        select(ResumeAnalysisRecord)
        .join(ranked, ranked.c.analysis_id == ResumeAnalysisRecord.id)
        .where(ranked.c.row_number == 1)
    )
    return {record.resume_id: record for record in records}


def list_user_resume_analyses(
    db: Session,
    user_id: int,
    resume_id: int,
) -> list[tuple[Resume, ResumeAnalysisRecord]]:
    selected_resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if selected_resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    return list(
        db.execute(
            select(Resume, ResumeAnalysisRecord)
            .join(
                ResumeAnalysisRecord,
                ResumeAnalysisRecord.resume_id == Resume.id,
            )
            .where(
                Resume.user_id == user_id,
                Resume.version_group_id == selected_resume.version_group_id,
            )
            .order_by(
                ResumeAnalysisRecord.created_at.desc(),
                ResumeAnalysisRecord.id.desc(),
            )
        ).all()
    )


def save_resume_analysis(
    db: Session,
    resume_id: int,
    analysis: ResumeAnalysis,
) -> ResumeAnalysisRecord:
    record = ResumeAnalysisRecord(
        resume_id=resume_id,
        analysis_json=analysis.model_dump(mode="json"),
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return record


def get_user_resume_file(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
) -> tuple[Resume, Path]:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")
    path = _resolve_stored_file(settings.resume_upload_dir, resume.file_path)
    if not path.is_file():
        raise ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        )
    return resume, path


def get_user_resume_for_analysis(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
) -> tuple[Resume, PdfTextResult]:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    path = _resolve_stored_file(settings.resume_upload_dir, resume.file_path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        ) from exc

    extraction = extract_pdf_text(data)
    if extraction.status == "no_extractable_text":
        raise ResumeUploadError(
            422,
            "empty_resume_text",
            "This resume has no extractable text to analyze.",
        )
    return resume, extraction


def delete_user_resume(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
) -> None:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    path = _resolve_stored_file(settings.resume_upload_dir, resume.file_path)
    if resume.is_primary:
        replacement = db.scalar(
            select(Resume)
            .where(
                Resume.user_id == user_id,
                Resume.id != resume_id,
            )
            .order_by(
                (Resume.version_group_id == resume.version_group_id).desc(),
                Resume.uploaded_at.desc(),
                Resume.id.desc(),
            )
            .limit(1)
        )
        resume.is_primary = False
        db.flush()
        if replacement is not None:
            replacement.is_primary = True
    db.execute(
        delete(ResumeAnalysisRecord).where(
            ResumeAnalysisRecord.resume_id == resume_id
        )
    )
    db.delete(resume)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.error(
            "Resume database record deleted but file cleanup failed for resume id %s (%s).",
            resume_id,
            type(exc).__name__,
        )
        raise ResumeUploadError(
            500,
            "resume_cleanup_failed",
            "The resume record was deleted, but its stored file could not be removed.",
        ) from exc

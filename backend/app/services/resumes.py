
import hashlib
import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict

import pymupdf
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import URL, make_url
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Resume, ResumeAnalysisRecord, User
from app.schemas.resume_analysis import ResumeAnalysis
from app.services.file_storage import (
    StorageError,
    StorageFileNotFound,
    delete_resume_file,
    read_resume_file,
)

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

    if safe_filename.replace("\\", "/").split("/")[-1].lower().endswith(".pdf") is False:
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

            text = "\n".join(
                page.get_text("text") for page in document
            ).strip()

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


def _storage_error(exc: Exception) -> ResumeUploadError:
    if isinstance(exc, StorageFileNotFound):
        return ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        )

    return ResumeUploadError(
        503,
        "resume_storage_unavailable",
        "Resume storage is temporarily unavailable. Please try again later.",
    )


def _resume_pdf_bytes(resume: Resume, settings: Settings | None = None) -> bytes:
    if resume.file_data is not None:
        return resume.file_data

    if settings is None:
        raise ResumeUploadError(
            404,
            "resume_file_unavailable",
            "The resume file is unavailable.",
        )

    try:
        return read_resume_file(settings, resume.file_path)
    except StorageError as exc:
        raise _storage_error(exc) from exc


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ResumeBackfillFailure(TypedDict):
    resume_id: int | None
    key: str | None
    reason: str
    expected_size: NotRequired[int]
    actual_size: NotRequired[int]
    source_sha256: NotRequired[str]


class ResumeBackfillReport(TypedDict):
    updated: int
    missing: int
    skipped: int
    failed: int
    would_update: int
    processed: int
    missing_keys: list[str]
    failed_keys: list[ResumeBackfillFailure]
    checksum_unavailable_keys: list[str]
    source_sha256: dict[str, str]
    rolled_back_keys: list[str]
    outcome_unknown_keys: list[str]
    dry_run: bool
    commit_outcome_unknown: bool
    rollback_failed: bool


def _configured_backfill_database_url(settings: Settings, db: Session) -> URL:
    try:
        configured_url = make_url(settings.database_url)
        bind = db.get_bind()
        bound_url = bind.url if isinstance(bind, Engine) else bind.engine.url
    except Exception as exc:
        raise ValueError(
            "The backfill database target could not be verified."
        ) from exc

    if configured_url != bound_url:
        raise ValueError(
            "The active database session does not match the configured database target."
        )

    return bound_url


def _is_production_backfill_target(
    settings: Settings,
    database_url: URL,
) -> bool:
    if (
        str(getattr(settings, "environment", "development"))
        .strip()
        .lower()
        == "production"
    ):
        return True

    host = (database_url.host or "").lower().rstrip(".")
    local_hosts = {"", "localhost", "127.0.0.1", "::1"}
    return database_url.get_backend_name() != "sqlite" and host not in local_hosts


def backfill_resume_file_data_from_local_files(
    db: Session,
    settings: Settings,
    *,
    root_dir: str | None = None,
    limit: int | None = None,
    dry_run: bool = True,
    allow_production: bool = False,
    checksum_manifest: Mapping[str, str] | None = None,
) -> ResumeBackfillReport:
    """Safely backfill file_data for legacy local uploads.

    Local originals and file_path values are preserved. Writes are transactional
    and are rolled back if any candidate cannot be validated or read back.
    """
    database_url = _configured_backfill_database_url(settings, db)
    if (
        _is_production_backfill_target(settings, database_url)
        and not allow_production
    ):
        raise ValueError(
            "Production resume backfill requires explicit allow_production=True."
        )
    if db.in_transaction() or db.new or db.dirty or db.deleted:
        raise ValueError(
            "Resume backfill requires a clean session with no active transaction."
        )
    if limit is not None and limit < 0:
        raise ValueError("Resume backfill limit cannot be negative.")

    upload_root = (
        Path(root_dir) if root_dir else Path(settings.resume_upload_dir)
    ).resolve()
    report: ResumeBackfillReport = {
        "updated": 0,
        "missing": 0,
        "skipped": 0,
        "failed": 0,
        "would_update": 0,
        "processed": 0,
        "missing_keys": [],
        "failed_keys": [],
        "checksum_unavailable_keys": [],
        "source_sha256": {},
        "rolled_back_keys": [],
        "outcome_unknown_keys": [],
        "dry_run": dry_run,
        "commit_outcome_unknown": False,
        "rollback_failed": False,
    }
    staged_keys: list[str] = []
    current_resume_id: int | None = None
    current_key: str | None = None
    commit_attempted = False

    def record_failure(
        reason: str,
        **details: int | str,
    ) -> None:
        report["failed"] += 1
        failure: ResumeBackfillFailure = {
            "resume_id": current_resume_id,
            "key": current_key,
            "reason": reason,
        }
        failure.update(details)
        report["failed_keys"].append(failure)

    def rollback_pending_changes() -> ResumeBackfillReport:
        report["updated"] = 0
        try:
            db.rollback()
        except Exception as exc:
            report["rollback_failed"] = True
            report["outcome_unknown_keys"] = list(staged_keys)
            logger.error(
                "Resume file-data backfill rollback failed: %s",
                type(exc).__name__,
            )
        else:
            if report["commit_outcome_unknown"]:
                report["outcome_unknown_keys"] = list(staged_keys)
            else:
                report["rolled_back_keys"] = list(staged_keys)
        return report

    try:
        candidate_query = select(
            Resume.id,
            Resume.file_data.is_not(None).label("has_file_data"),
        ).order_by(Resume.id)
        if limit is not None:
            candidate_query = candidate_query.limit(limit)

        candidates = db.execute(candidate_query).all()
        for resume_id, already_migrated in candidates:
            current_resume_id = resume_id
            current_key = None
            report["processed"] += 1
            if already_migrated:
                report["skipped"] += 1
                continue

            resume = db.scalar(
                select(Resume)
                .where(Resume.id == resume_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if resume is None:
                record_failure("record_disappeared")
                if not dry_run:
                    return rollback_pending_changes()
                continue
            if resume.file_data is not None:
                report["skipped"] += 1
                continue

            current_key = resume.file_path
            source_path = (upload_root / Path(current_key).name).resolve()
            if source_path.parent != upload_root:
                record_failure("unsafe_local_path")
                if not dry_run:
                    return rollback_pending_changes()
                continue
            if not source_path.is_file():
                report["missing"] += 1
                report["missing_keys"].append(current_key)
                if not dry_run:
                    record_failure("missing_file")
                    return rollback_pending_changes()
                continue

            try:
                payload = source_path.read_bytes()
            except OSError:
                record_failure("read_error")
                if not dry_run:
                    return rollback_pending_changes()
                continue

            source_sha256 = _sha256_bytes(payload)
            report["source_sha256"][current_key] = source_sha256
            if not payload:
                record_failure("empty_file", source_sha256=source_sha256)
                if not dry_run:
                    return rollback_pending_changes()
                continue

            expected_sha256 = (
                checksum_manifest.get(current_key)
                if checksum_manifest is not None
                else None
            )
            if expected_sha256 is None:
                report["checksum_unavailable_keys"].append(current_key)
            elif not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
                record_failure("invalid_manifest_checksum")
                if not dry_run:
                    return rollback_pending_changes()
                continue
            elif source_sha256 != expected_sha256.lower():
                record_failure(
                    "trusted_checksum_mismatch",
                    source_sha256=source_sha256,
                )
                if not dry_run:
                    return rollback_pending_changes()
                continue

            if (
                resume.file_size_bytes is not None
                and resume.file_size_bytes != len(payload)
            ):
                record_failure(
                    "size_mismatch",
                    expected_size=resume.file_size_bytes,
                    actual_size=len(payload),
                    source_sha256=source_sha256,
                )
                if not dry_run:
                    return rollback_pending_changes()
                continue

            if dry_run:
                report["would_update"] += 1
                continue

            original_file_path = resume.file_path
            resume.file_data = payload
            resume.file_size_bytes = len(payload)
            staged_keys.append(current_key)
            db.flush()
            db.refresh(
                resume,
                attribute_names=["file_data", "file_size_bytes", "file_path"],
            )
            if (
                resume.file_path != original_file_path
                or resume.file_data is None
                or len(resume.file_data) != len(payload)
                or resume.file_size_bytes != len(payload)
                or _sha256_bytes(resume.file_data) != source_sha256
            ):
                record_failure(
                    "database_readback_mismatch",
                    source_sha256=source_sha256,
                )
                return rollback_pending_changes()

        if dry_run or not staged_keys:
            db.rollback()
            return report

        commit_attempted = True
        db.commit()
        report["updated"] = len(staged_keys)
    except Exception as exc:
        record_failure("database_error")
        report["updated"] = 0
        report["commit_outcome_unknown"] = commit_attempted
        rollback_pending_changes()
        logger.error(
            "Resume file-data backfill aborted: %s",
            type(exc).__name__,
        )
    return report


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

    stored_name = f"{uuid.uuid4().hex}.pdf"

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
                    select(Resume.id)
                    .where(
                        Resume.user_id == user.id,
                        Resume.is_primary.is_(True),
                    )
                    .limit(1)
                )
                is None
            )

        resume = Resume(
            user_id=user.id,
            file_name=safe_filename,
            file_path=stored_name,
            file_data=data,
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

    except Exception as exc:
        db.rollback()

        if isinstance(exc, StorageError):
            raise _storage_error(exc) from exc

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

    data = _resume_pdf_bytes(resume, settings)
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
    ).update(
        {Resume.is_primary: False},
        synchronize_session="fetch",
    )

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


def update_resume_technical_skills(
    db: Session,
    user_id: int,
    resume_id: int,
    technical_skills: list[str],
) -> ResumeAnalysis:
    record = db.scalar(
        select(ResumeAnalysisRecord)
        .join(Resume, Resume.id == ResumeAnalysisRecord.resume_id)
        .where(
            ResumeAnalysisRecord.resume_id == resume_id,
            Resume.user_id == user_id,
        )
        .order_by(ResumeAnalysisRecord.created_at.desc(), ResumeAnalysisRecord.id.desc())
        .limit(1)
    )
    if record is None:
        raise ResumeUploadError(
            404,
            "analysis_not_found",
            "Analyze this resume before updating its technical skills.",
        )

    updated_analysis = dict(record.analysis_json)
    updated_analysis["technical_skills"] = technical_skills
    analysis = ResumeAnalysis.model_validate(updated_analysis)
    record.analysis_json = analysis.model_dump(mode="json")
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(record)
    return analysis


def get_user_resume_file(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
) -> tuple[Resume, bytes]:
    resume = db.scalar(
        select(Resume).where(
            Resume.id == resume_id,
            Resume.user_id == user_id,
        )
    )

    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    return resume, _resume_pdf_bytes(resume, settings)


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

    data = _resume_pdf_bytes(resume, settings)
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

    stored_name = resume.file_path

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
        delete_resume_file(settings, stored_name)
    except StorageError as exc:
        logger.error(
            "Resume record deleted but stored file cleanup failed for resume id %s.",
            resume_id,
        )
        raise ResumeUploadError(
            500,
            "resume_cleanup_failed",
            "The resume record was deleted, but its stored file could not be removed.",
        ) from exc

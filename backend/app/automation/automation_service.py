import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Callable
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.automation.browser_manager import BrowserAutomationError, BrowserManager
from app.automation.job_deduplicator import deduplicate_jobs, same_job
from app.automation.job_discovery import (
    JobSourceConfigurationError,
    configured_job_sources,
    fetch_source_jobs,
)
from app.automation.job_filters import filter_job
from app.automation.job_normalizer import normalize_job
from app.core.config import Settings
from app.models import AutomationRun, Job, User
from app.schemas.automation import (
    AutomationJobResult,
    AutomationRunResponse,
    AutomationSearchRequest,
    AutomationSourceResult,
    AutomationStatus,
    AutomationSummary,
)
from app.schemas.jobs import JobCreateRequest
from app.automation.job_normalizer import RawJobListing
from app.services.gemini import GeminiAnalysisError, analyze_resume_text
from app.services.jobs import create_saved_job
from app.services.resumes import ResumeUploadError, get_user_resume_for_analysis

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _StoredAutomation:
    user_id: int
    response: AutomationRunResponse
    expires_at: datetime


class AutomationHistoryStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: OrderedDict[UUID, _StoredAutomation] = OrderedDict()

    def put(
        self,
        user_id: int,
        response: AutomationRunResponse,
        settings: Settings,
        db: Session | None = None,
    ) -> None:
        now = datetime.now(UTC)
        record = _StoredAutomation(
            user_id=user_id,
            response=response,
            expires_at=now
            + timedelta(seconds=settings.automation_history_ttl_seconds),
        )
        with self._lock:
            self._remove_expired(now)
            self._records[response.automation_id] = record
            self._records.move_to_end(response.automation_id)
            while len(self._records) > settings.automation_history_max_entries:
                self._records.popitem(last=False)
        if db is not None:
            record = db.scalar(
                select(AutomationRun).where(
                    AutomationRun.automation_id == str(response.automation_id)
                )
            )
            payload = {
                "status": response.status,
                "discovered_count": response.discovered_count,
                "filtered_count": response.filtered_count,
                "saved_count": response.saved_count,
                "duplicate_count": response.duplicate_count,
                "save_failed_count": response.save_failed_count,
                "sources": [source.model_dump(mode="json") for source in response.sources],
                "results": [result.model_dump(mode="json") for result in response.results],
                "started_at": response.started_at,
                "completed_at": response.completed_at,
            }
            if record is None:
                db.add(AutomationRun(
                    automation_id=str(response.automation_id),
                    user_id=user_id,
                    automation_type="job_discovery",
                    **payload,
                ))
            else:
                for field, value in payload.items():
                    setattr(record, field, value)
            db.commit()

    def get(
        self,
        user_id: int,
        automation_id: UUID,
        db: Session | None = None,
    ) -> AutomationRunResponse:
        now = datetime.now(UTC)
        if db is not None:
            record = db.scalar(
                select(AutomationRun).where(
                    AutomationRun.user_id == user_id,
                    AutomationRun.automation_id == str(automation_id),
                )
            )
            if record is None:
                raise AutomationNotFoundError
            return AutomationRunResponse(
                automation_id=UUID(record.automation_id),
                status=record.status,
                discovered_count=record.discovered_count,
                filtered_count=record.filtered_count,
                saved_count=record.saved_count,
                duplicate_count=record.duplicate_count,
                save_failed_count=record.save_failed_count,
                sources=[AutomationSourceResult.model_validate(source) for source in (record.sources or [])],
                started_at=record.started_at,
                completed_at=record.completed_at or record.started_at,
                results=[AutomationJobResult.model_validate(result) for result in (record.results or [])],
            )
        with self._lock:
            self._remove_expired(now)
            record = self._records.get(automation_id)
            if record is None or record.user_id != user_id:
                raise AutomationNotFoundError
            return record.response

    def history(
        self,
        user_id: int,
        db: Session | None = None,
        limit: int | None = None,
    ) -> list[AutomationSummary]:
        now = datetime.now(UTC)
        if db is not None:
            statement = (
                select(AutomationRun)
                .where(AutomationRun.user_id == user_id)
                .order_by(AutomationRun.started_at.desc(), AutomationRun.id.desc())
            )
            if limit is not None:
                statement = statement.limit(limit)
            records = list(db.scalars(statement))
            return [
                AutomationSummary(
                    automation_id=UUID(record.automation_id),
                    status=record.status,
                    discovered_count=record.discovered_count,
                    filtered_count=record.filtered_count,
                    saved_count=record.saved_count,
                    duplicate_count=record.duplicate_count,
                    save_failed_count=record.save_failed_count,
                    sources=[
                        AutomationSourceResult.model_validate(source)
                        for source in (record.sources or [])
                    ],
                    started_at=record.started_at,
                    completed_at=record.completed_at or record.started_at,
                )
                for record in records
            ]
        with self._lock:
            self._remove_expired(now)
            return [
                AutomationSummary.model_validate(
                    record.response.model_dump(exclude={"results"})
                )
                for record in reversed(self._records.values())
                if record.user_id == user_id
            ]

    def count(self, user_id: int, db: Session | None = None) -> int:
        if db is not None:
            from sqlalchemy import func
            return int(db.scalar(
                select(func.count(AutomationRun.id)).where(
                    AutomationRun.user_id == user_id
                )
            ) or 0)
        with self._lock:
            return sum(
                1
                for record in self._records.values()
                if record.user_id == user_id
            )

    def _remove_expired(self, now: datetime) -> None:
        expired = [
            automation_id
            for automation_id, record in self._records.items()
            if record.expires_at <= now
        ]
        for automation_id in expired:
            self._records.pop(automation_id, None)


class SourceRequestLimiter:
    def __init__(self, maximum_sources: int = 1000) -> None:
        self._lock = threading.Lock()
        self._last_request: OrderedDict[str, float] = OrderedDict()
        self._maximum_sources = maximum_sources

    def reserve(
        self,
        key: str,
        minimum_interval_seconds: int,
    ) -> bool:
        now = time.monotonic()
        with self._lock:
            previous = self._last_request.get(key)
            if (
                previous is not None
                and now - previous < minimum_interval_seconds
            ):
                return False
            self._last_request[key] = now
            self._last_request.move_to_end(key)
            while len(self._last_request) > self._maximum_sources:
                self._last_request.popitem(last=False)
            return True


class AutomationNotFoundError(Exception):
    pass


class AutomationServiceError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


automation_history = AutomationHistoryStore()
source_request_limiter = SourceRequestLimiter()


def _response(
    automation_id: UUID,
    status: AutomationStatus,
    sources: list[AutomationSourceResult],
    *,
    discovered_count: int,
    filtered_count: int,
    saved_count: int,
    duplicate_count: int,
    save_failed_count: int,
    started_at: datetime,
    results: list[AutomationJobResult],
) -> AutomationRunResponse:
    return AutomationRunResponse(
        automation_id=automation_id,
        status=status,
        discovered_count=discovered_count,
        filtered_count=filtered_count,
        saved_count=saved_count,
        duplicate_count=duplicate_count,
        save_failed_count=save_failed_count,
        sources=sources,
        started_at=started_at,
        completed_at=datetime.now(UTC),
        results=results,
    )


def _save_discovered_job(
    db: Session,
    user_id: int,
    result: AutomationJobResult,
) -> tuple[int, bool]:
    db.execute(
        select(User.id).where(User.id == user_id).with_for_update()
    ).scalar_one()
    existing_jobs = db.scalars(select(Job).where(Job.user_id == user_id)).all()
    for existing in existing_jobs:
        if same_job(
            left_url=existing.job_url,
            left_title=existing.title,
            left_company=existing.company,
            left_location=existing.location,
            right_url=str(result.job_url),
            right_title=result.title,
            right_company=result.company,
            right_location=result.location,
        ):
            existing_id = existing.id
            db.rollback()
            return existing_id, True

    user = db.get(User, user_id)
    if user is None:
        db.rollback()
        raise ValueError("Authenticated user no longer exists.")
    job, _ = create_saved_job(
        db,
        user,
        JobCreateRequest(
            title=result.title,
            company=result.company,
            location=result.location,
            description=result.description,
            job_url=str(result.job_url),
        ),
    )
    return job.id, False


def discover_jobs(
    db: Session,
    user_id: int,
    criteria: AutomationSearchRequest,
    settings: Settings,
    *,
    manager_factory: Callable[[Settings], BrowserManager] = BrowserManager,
    source_fetcher: Callable[..., list[RawJobListing]] = fetch_source_jobs,
    history_store: AutomationHistoryStore = automation_history,
    request_limiter: SourceRequestLimiter = source_request_limiter,
) -> AutomationRunResponse:
    started_at = datetime.now(UTC)
    automation_id = uuid4()
    result_limit = min(criteria.max_results, settings.automation_max_results, 50)
    effective_criteria = criteria.model_copy(
        update={"max_results": result_limit}
    )
    history_store.put(
        user_id,
        AutomationRunResponse(
            automation_id=automation_id,
            status="running",
            discovered_count=0,
            filtered_count=0,
            saved_count=0,
            duplicate_count=0,
            save_failed_count=0,
            sources=[],
            started_at=started_at,
            completed_at=started_at,
            results=[],
        ),
        settings,
        db=db,
    )

    try:
        sources = configured_job_sources(settings)
    except JobSourceConfigurationError:
        logger.warning("Job discovery sources have invalid configuration.")
        final = _response(
            automation_id,
            "failed",
            [
                AutomationSourceResult(
                    source="configured_sources",
                    status="failed",
                    discovered_count=0,
                    message="Configured job sources are invalid.",
                )
            ],
            discovered_count=0,
            filtered_count=0,
            saved_count=0,
            duplicate_count=0,
            save_failed_count=0,
            started_at=started_at,
            results=[],
        )
        history_store.put(user_id, final, settings, db=db)
        return final

    if not sources:
        final = _response(
            automation_id,
            "source_unconfigured",
            [
                AutomationSourceResult(
                    source="official_public_job_boards",
                    status="not_configured",
                    discovered_count=0,
                    message="No official public job-board sources are configured.",
                )
            ],
            discovered_count=0,
            filtered_count=0,
            saved_count=0,
            duplicate_count=0,
            save_failed_count=0,
            started_at=started_at,
            results=[],
        )
        history_store.put(user_id, final, settings, db=db)
        return final

    if criteria.resume_id is not None:
        try:
            _, extraction = get_user_resume_for_analysis(
                db,
                user_id,
                criteria.resume_id,
                settings,
            )
            if len(extraction.text) > 50_000:
                raise AutomationServiceError(
                    413,
                    "resume_too_large",
                    "The selected resume exceeds the analysis size limit.",
                )
            analysis = analyze_resume_text(extraction.text, settings)
        except (ResumeUploadError, GeminiAnalysisError, AutomationServiceError) as exc:
            if isinstance(exc, AutomationServiceError):
                service_error = exc
            else:
                service_error = AutomationServiceError(
                    exc.status_code,
                    exc.code,
                    exc.message,
                )
            failed = _response(
                automation_id,
                "failed",
                [
                    AutomationSourceResult(
                        source="resume_analysis",
                        status="failed",
                        discovered_count=0,
                        message=service_error.message,
                    )
                ],
                discovered_count=0,
                filtered_count=0,
                saved_count=0,
                duplicate_count=0,
                save_failed_count=0,
                started_at=started_at,
                results=[],
            )
            history_store.put(user_id, failed, settings, db=db)
            if service_error is exc:
                raise
            raise service_error from exc
        else:
            resume_skills = analysis.technical_skills
            all_skills = list(
                dict.fromkeys([*criteria.skills, *resume_skills])
            )[:20]
            effective_criteria = effective_criteria.model_copy(
                update={"skills": all_skills}
            )

    source_results: list[AutomationSourceResult] = []
    raw_listings: list[RawJobListing] = []
    try:
        with manager_factory(settings) as manager:
            for source in sources:
                source_label = f"{source.provider}:{source.company_name}"
                source_key = f"{source.provider}:{source.board_name}"
                if not request_limiter.reserve(
                    source_key,
                    settings.automation_source_min_interval_seconds,
                ):
                    source_results.append(
                        AutomationSourceResult(
                            source=source_label,
                            status="rate_limited",
                            discovered_count=0,
                            message=(
                                "This public source was queried recently. "
                                "Try again after the configured interval."
                            ),
                        )
                    )
                    continue
                try:
                    listings = source_fetcher(
                        manager,
                        source,
                        max_results=result_limit,
                    )
                except BrowserAutomationError as exc:
                    logger.info(
                        "A configured job source was unavailable (%s).",
                        exc.code,
                    )
                    source_results.append(
                        AutomationSourceResult(
                            source=source_label,
                            status=(
                                "source_requires_manual_access"
                                if exc.code
                                in {
                                    "source_url_blocked",
                                    "source_requires_manual_access",
                                }
                                else "failed"
                            ),
                            discovered_count=0,
                            message=exc.message,
                        )
                    )
                    continue
                except Exception as exc:
                    logger.warning(
                        "A configured job source failed (%s).",
                        type(exc).__name__,
                    )
                    source_results.append(
                        AutomationSourceResult(
                            source=source_label,
                            status="failed",
                            discovered_count=0,
                            message="The configured source could not be processed.",
                        )
                    )
                    continue
                raw_listings.extend(listings)
                source_results.append(
                    AutomationSourceResult(
                        source=source_label,
                        status="completed",
                        discovered_count=len(listings),
                    )
                )
    except BrowserAutomationError as exc:
        logger.warning("Browser automation could not start (%s).", exc.code)
        source_results = [
            AutomationSourceResult(
                source=f"{source.provider}:{source.company_name}",
                status="failed",
                discovered_count=0,
                message=exc.message,
            )
            for source in sources
        ]
    except Exception as exc:
        logger.error(
            "Unexpected job discovery failure (%s).",
            type(exc).__name__,
        )
        source_results = [
            AutomationSourceResult(
                source=f"{source.provider}:{source.company_name}",
                status="failed",
                discovered_count=0,
                message="The configured source could not be processed.",
            )
            for source in sources
        ]

    normalized = []
    for listing in raw_listings:
        result = normalize_job(
            listing,
            description_limit=settings.automation_max_description_chars,
        )
        if result is None:
            continue
        passed, matched_skills = filter_job(result, effective_criteria)
        if passed:
            result.matched_skills = matched_skills
            normalized.append(result)
    filtered_count = len(normalized)
    unique, duplicate_count = deduplicate_jobs(normalized)

    results: list[AutomationJobResult] = []
    saved_count = 0
    save_failed_count = 0
    for result in unique[:result_limit]:
        if not result.description:
            result.description = "Description not provided by the source."
        try:
            job_id, duplicate = _save_discovered_job(db, user_id, result)
        except Exception as exc:
            db.rollback()
            save_failed_count += 1
            logger.warning(
                "A discovered job could not be saved (%s).",
                type(exc).__name__,
            )
            continue
        result.saved_job_id = job_id
        result.duplicate = duplicate
        if duplicate:
            duplicate_count += 1
        else:
            saved_count += 1
        results.append(result)

    failed_sources = sum(
        source.status
        in ("failed", "source_requires_manual_access", "rate_limited")
        for source in source_results
    )
    completed_sources = sum(
        source.status == "completed" for source in source_results
    )
    if failed_sources and completed_sources:
        status = "partial"
    elif failed_sources:
        status = "failed"
    else:
        status = "completed"
    if save_failed_count:
        source_results.append(
            AutomationSourceResult(
                source="database_save",
                status="failed",
                discovered_count=0,
                message="One or more matching jobs could not be saved.",
            )
        )
        status = "partial" if completed_sources else "failed"
    final = _response(
        automation_id,
        status,
        source_results,
        discovered_count=sum(
            source.discovered_count for source in source_results
        ),
        filtered_count=filtered_count,
        saved_count=saved_count,
        duplicate_count=duplicate_count,
        save_failed_count=save_failed_count,
        started_at=started_at,
        results=results,
    )
    history_store.put(user_id, final, settings, db=db)
    return final

import asyncio
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from typing import Callable, cast

import httpx
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.automation.job_normalizer import (
    RawJobListing,
    canonicalize_job_url,
    normalize_job,
)
from app.automation.job_discovery import JobSourceConfigurationError
from app.core.config import Settings
from app.integrations.job_sources.base import JobBoard, JobSourceError
from app.integrations.job_sources.registry import (
    API_PROVIDERS,
    configured_boards,
    provider_capabilities,
)
from app.models import Application, Job, Resume, User
from app.schemas.job_discovery import (
    DiscoveredJob,
    DiscoveredJobSaveRequest,
    EmploymentType,
    JobProvider,
    JobSearchRequest,
    JobSearchResponse,
    ProviderCapability,
    WorkMode,
)
from app.schemas.resume_analysis import ResumeAnalysis
from app.services.jobs import (
    create_saved_job,
    ensure_application_tracker,
    get_saved_job,
)
from app.services.resumes import get_latest_resume_analyses, get_primary_resume

logger = logging.getLogger(__name__)
MAX_CACHE_ENTRIES = 500
MAX_PROVIDER_JOBS = 500
CACHE: OrderedDict[
    tuple[str, str, str],
    tuple[float, datetime, list[RawJobListing]],
] = OrderedDict()
IN_FLIGHT: dict[
    tuple[int, str, str, str],
    asyncio.Task[tuple[list[RawJobListing], str | None, datetime]],
] = {}
_cache_lock = threading.RLock()


class JobDiscoveryError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


class SearchRateLimiter:
    def __init__(self, limit: int = 20, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._requests: dict[int, list[float]] = {}
        self._lock = threading.Lock()

    def reserve(self, user_id: int) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = [
                timestamp
                for timestamp in self._requests.get(user_id, [])
                if now - timestamp < self.window_seconds
            ]
            if len(recent) >= self.limit:
                self._requests[user_id] = recent
                return False
            recent.append(now)
            self._requests[user_id] = recent
            return True


search_rate_limiter = SearchRateLimiter()


def _request_fingerprint(request: JobSearchRequest) -> str:
    filters = request.model_dump(
        exclude={"page", "page_size", "resume_id", "sources", "sort", "refresh"},
        mode="json",
    )
    serialized = json.dumps(filters, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _cache_get(
    provider: str,
    board_name: str,
    fingerprint: str,
) -> tuple[datetime, list[RawJobListing]] | None:
    key = provider, board_name, fingerprint
    with _cache_lock:
        entry = CACHE.get(key)
        if entry is None:
            return None
        expires_at, fetched_at, jobs = entry
        if expires_at <= time.monotonic():
            del CACHE[key]
            return None
        CACHE.move_to_end(key)
        return fetched_at, list(jobs)


def _cache_put(
    provider: str,
    board_name: str,
    fingerprint: str,
    jobs: list[RawJobListing],
    ttl: int,
    fetched_at: datetime,
) -> None:
    key = provider, board_name, fingerprint
    with _cache_lock:
        CACHE[key] = (time.monotonic() + ttl, fetched_at, list(jobs))
        CACHE.move_to_end(key)
        while len(CACHE) > MAX_CACHE_ENTRIES:
            CACHE.popitem(last=False)


def _employment_type(value: str | None) -> str | None:
    normalized = (value or "").strip().casefold().replace("-", "_").replace(" ", "_")
    aliases = {
        "full_time": "full_time",
        "fulltime": "full_time",
        "part_time": "part_time",
        "parttime": "part_time",
        "intern": "internship",
        "internship": "internship",
        "contract": "contract",
        "temporary": "temporary",
        "temp": "temporary",
    }
    return aliases.get(normalized)


def _work_mode(value: str | None) -> str | None:
    normalized = (value or "").strip().casefold()
    if "remote" in normalized:
        return "remote"
    if "hybrid" in normalized:
        return "hybrid"
    if any(token in normalized for token in ("onsite", "on-site", "in-office", "office")):
        return "onsite"
    return None


def _salary_period(value: str | None) -> str | None:
    normalized = (value or "").casefold()
    if "year" in normalized:
        return "year"
    if "month" in normalized:
        return "month"
    if "hour" in normalized:
        return "hour"
    return normalized or None


def _matches_experience(actual: str | None, expected: str) -> bool:
    normalized_actual = (actual or "").casefold()
    normalized_expected = expected.strip().casefold()
    if normalized_actual == normalized_expected:
        return True
    aliases = {
        "fresher": {"fresher", "new graduate", "fresh graduate"},
        "entry_level": {"entry-level", "entry level", "junior"},
        "entry-level": {"entry-level", "entry level", "junior"},
        "internship": {"internship", "intern"},
        "experienced": {"experienced", "mid-level", "senior"},
    }
    return normalized_actual in aliases.get(normalized_expected, set())


import re

ROLE_STOP_WORDS = frozenset(
    {"find", "me", "for", "a", "an", "the", "role", "roles", "job", "jobs", "opening", "openings", "position", "positions", "remote", "hybrid", "onsite", "on-site", "in", "at", "with"}
)
ROLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "designer": ("design", "designer"),
    "design": ("design", "designer"),
    "developer": ("developer", "engineer", "dev"),
    "engineer": ("engineer", "developer"),
    "ux": ("ux", "user experience"),
    "ui": ("ui", "user interface"),
}


def _keyword_tokens(query: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9+#./-]+", query.casefold())
    meaningful = [token for token in raw_tokens if token not in ROLE_STOP_WORDS and len(token) > 1]
    return meaningful or [token for token in raw_tokens if len(token) > 1]


def _token_matches_text(token: str, haystack: str) -> bool:
    candidates = ROLE_SYNONYMS.get(token, (token,))
    for candidate in candidates:
        if re.search(rf"\b{re.escape(candidate)}\b", haystack):
            return True
    return False


def _matches_keywords(job: DiscoveredJob, keywords: str) -> bool:
    cleaned = keywords.strip().casefold()
    if not cleaned:
        return True
    title_text = job.title.casefold()
    if cleaned in title_text:
        return True
    tokens = _keyword_tokens(cleaned)
    if not tokens:
        return True
    if all(_token_matches_text(token, title_text) for token in tokens):
        return True
    # Only fall back to description matching for single-token queries where the title didn't match.
    if len(tokens) == 1:
        haystack = f"{job.title} {job.company} {job.description} {' '.join(job.skills)}".casefold()
        return _token_matches_text(tokens[0], haystack)
    return False


def _filter_job(job: DiscoveredJob, request: JobSearchRequest) -> bool:
    if request.keywords and not _matches_keywords(job, request.keywords):
        return False
    for skill in filter(None, request.skills):
        if not _token_matches_text(
            skill.casefold().strip(),
            f"{job.title} {job.company} {job.description} {' '.join(job.skills)}".casefold(),
        ):
            return False
    if request.company and request.company.casefold() not in job.company.casefold():
        return False
    if request.location and (
        not job.location
        or request.location.casefold() not in job.location.casefold()
    ):
        return False
    if request.employment_types and job.employment_type not in request.employment_types:
        return False
    if request.experience_levels and not any(
        _matches_experience(job.experience_level, expected)
        for expected in request.experience_levels
    ):
        return False
    if request.work_modes and job.work_mode not in request.work_modes:
        return False
    if request.posted_within_days is not None:
        if job.posted_at is None:
            return False
        posted_at = job.posted_at
        if posted_at.tzinfo is None:
            posted_at = posted_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - posted_at > timedelta(days=request.posted_within_days):
            return False
    salary_filters = any(
        value is not None
        for value in (request.salary_min, request.salary_max, request.salary_currency, request.salary_period)
    )
    if salary_filters:
        if job.salary_min is None and job.salary_max is None:
            return False
        if request.salary_currency and job.salary_currency != request.salary_currency:
            return False
        if request.salary_period and job.salary_period != request.salary_period:
            return False
        if request.salary_min is not None and (
            job.salary_max is None or job.salary_max < request.salary_min
        ):
            return False
        if request.salary_max is not None and (
            job.salary_min is None or job.salary_min > request.salary_max
        ):
            return False
    return True


def _canonical_key(job: DiscoveredJob) -> tuple[str, str]:
    if job.external_job_id:
        return "provider_id", f"{job.provider}:{job.external_job_id}"
    try:
        return "url", canonicalize_job_url(str(job.job_url))
    except ValueError:
        return (
            "fields",
            "|".join(
                (job.company.casefold().strip(), job.title.casefold().strip(), (job.location or "").casefold().strip())
            ),
        )


def _deduplicate(jobs: list[DiscoveredJob]) -> list[DiscoveredJob]:
    merged: list[DiscoveredJob] = []
    identities: dict[tuple[str, str], int] = {}
    for job in jobs:
        identity = _canonical_key(job)
        existing_index = identities.get(identity)
        if existing_index is None:
            identities[identity] = len(merged)
            job.sources = [job.provider]
            merged.append(job)
            continue
        existing = merged[existing_index]
        existing.sources = sorted(set([*existing.sources, job.provider]))
        existing.duplicate_count += 1
        if len(job.description) > len(existing.description):
            job.sources = existing.sources
            job.duplicate_count = existing.duplicate_count
            merged[existing_index] = job
    return merged


def _job_from_raw(
    listing: RawJobListing,
    *,
    fetched_at: datetime,
    provider: str,
) -> DiscoveredJob | None:
    normalized = normalize_job(listing)
    if normalized is None:
        return None
    return DiscoveredJob(
        id=f"{provider}:{normalized.source_job_id or str(normalized.job_url)}",
        provider=cast(JobProvider, provider),
        sources=[provider],
        external_job_id=normalized.source_job_id,
        title=normalized.title,
        company=normalized.company,
        location=normalized.location,
        description=normalized.description,
        employment_type=cast(EmploymentType | None, _employment_type(normalized.employment_type)),
        experience_level=normalized.experience_level,
        work_mode=cast(WorkMode | None, _work_mode(normalized.work_mode)),
        skills=normalized.required_skills,
        salary_min=normalized.salary_min,
        salary_max=normalized.salary_max,
        salary_currency=normalized.salary_currency,
        salary_period=_salary_period(normalized.salary_period),
        department=normalized.department,
        team=normalized.team,
        posted_at=normalized.posted_at,
        application_deadline=normalized.application_deadline,
        job_url=normalized.job_url,
        apply_url=normalized.apply_url,
        fetched_at=fetched_at,
    )


def _apply_resume_match(
    db: Session,
    user_id: int,
    resume_id: int | None,
    jobs: list[DiscoveredJob],
) -> int | None:
    resume = (
        db.scalar(
            select(Resume).where(
                Resume.id == resume_id,
                Resume.user_id == user_id,
            )
        )
        if resume_id is not None
        else get_primary_resume(db, user_id)
    )
    if resume_id is not None and resume is None:
        raise JobDiscoveryError(404, "resume_not_found", "Resume not found.")
    if resume is None:
        return None
    analyses = get_latest_resume_analyses(db, user_id, [resume.id])
    record = analyses.get(resume.id)
    if record is None:
        from app.services.resume_matcher import (
            _load_profile_for_resume,
            score_job_against_profile,
        )
        from app.core.config import get_settings

        profile, _ = _load_profile_for_resume(db, user_id, resume, get_settings())
        if profile.get("technical_skills"):
            for job in jobs:
                scored = score_job_against_profile(
                    profile,
                    title=job.title,
                    company=job.company,
                    description=job.description,
                    location=job.location,
                    explicit_skills=job.skills,
                    experience_level=job.experience_level,
                    employment_type=job.employment_type,
                    work_mode=job.work_mode,
                )
                job.match_score = scored["match_score"]
                job.matching_skills = scored["matching_skills"]
                job.missing_skills = scored["missing_skills"]
                job.relevant_resume_highlights = list(scored["matching_skills"])
                job.experience_compatibility = scored["experience_compatibility"]
                job.match_explanation = scored["explanation"]
        else:
            for job in jobs:
                job.match_explanation = (
                    "No saved resume analysis or extractable skills are available yet; "
                    "upload a text-based PDF or run analysis to compute match scores."
                )
        return resume.id
    analysis = ResumeAnalysis.model_validate(record.analysis_json)
    from app.core.config import get_settings
    from app.services.resume_matcher import (
        _load_profile_for_resume,
        score_job_against_profile,
    )

    profile, _ = _load_profile_for_resume(db, user_id, resume, get_settings())
    resume_skills = {skill.casefold(): skill for skill in analysis.technical_skills}
    for key, skill in resume_skills.items():
        if key not in {s.casefold() for s in profile.get("technical_skills", [])}:
            profile.setdefault("technical_skills", []).append(skill)
    for job in jobs:
        if not job.skills:
            scored = score_job_against_profile(
                profile,
                title=job.title,
                company=job.company,
                description=job.description,
                location=job.location,
                explicit_skills=job.skills,
                experience_level=job.experience_level,
                employment_type=job.employment_type,
                work_mode=job.work_mode,
            )
            if not scored["matching_skills"] and not scored["missing_skills"]:
                job.match_score = None
                job.matching_skills = []
                job.missing_skills = []
                job.relevant_resume_highlights = []
                job.experience_compatibility = "unknown"
                job.match_explanation = (
                    "No structured or recognized skills were found in this listing "
                    "to compute an accurate match score."
                )
            else:
                job.match_score = scored["match_score"]
                job.matching_skills = scored["matching_skills"]
                job.missing_skills = scored["missing_skills"]
                job.relevant_resume_highlights = list(scored["matching_skills"])
                job.experience_compatibility = scored["experience_compatibility"]
                job.match_explanation = scored["explanation"]
            continue
        required = {skill.casefold(): skill for skill in job.skills}
        job.matching_skills = [
            required[key] for key in required.keys() & resume_skills.keys()
        ]
        job.relevant_resume_highlights = list(job.matching_skills)
        job.missing_skills = [
            skill for key, skill in required.items() if key not in resume_skills
        ]
        coverage = len(job.matching_skills) / len(required) if required else 0
        job.match_score = round(coverage * 100)
        if job.experience_level is None:
            job.experience_compatibility = "unknown"
        job.match_explanation = (
            "Deterministic required-skill overlap. Experience compatibility is not "
            "scored because provider data does not establish resume experience."
        )
    return resume.id


async def _fetch_board(
    client: httpx.AsyncClient,
    board: JobBoard,
    request: JobSearchRequest,
    settings: Settings,
    semaphore: asyncio.Semaphore,
) -> tuple[JobBoard, list[RawJobListing], str | None, datetime]:
    provider = API_PROVIDERS[board.provider]
    cache_key = _request_fingerprint(request)
    cache_board_name = f"{board.board_name}:{board.company_name}"
    cached = (
        None
        if request.refresh
        else _cache_get(board.provider, cache_board_name, cache_key)
    )
    if cached is not None:
        fetched_at, listings = cached
        return board, listings, None, fetched_at

    async def retrieve() -> tuple[list[RawJobListing], str | None, datetime]:
        async with semaphore:
            try:
                listings = (
                    await provider.fetch(
                        client,
                        board,
                        float(settings.job_discovery_request_timeout_seconds),
                    )
                )[:MAX_PROVIDER_JOBS]
                fetched_at = datetime.now(UTC)
                _cache_put(
                    board.provider,
                    cache_board_name,
                    cache_key,
                    listings,
                    settings.job_discovery_cache_ttl_seconds,
                    fetched_at,
                )
                return listings, None, fetched_at
            except JobSourceError as exc:
                return [], exc.message, datetime.now(UTC)
            except Exception as exc:
                logger.warning(
                    "A job provider failed (%s).",
                    type(exc).__name__,
                )
                return (
                    [],
                    "The public job provider could not be processed.",
                    datetime.now(UTC),
                )

    inflight_key = (
        id(asyncio.get_running_loop()),
        board.provider,
        cache_board_name,
        cache_key,
    )
    task = IN_FLIGHT.get(inflight_key)
    if task is None:
        task = asyncio.create_task(retrieve())
        IN_FLIGHT[inflight_key] = task
    try:
        listings, error, fetched_at = await task
    finally:
        if task.done() and IN_FLIGHT.get(inflight_key) is task:
            del IN_FLIGHT[inflight_key]
    return board, listings, error, fetched_at


async def search_jobs(
    db: Session,
    user_id: int,
    request: JobSearchRequest,
    settings: Settings,
    *,
    client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> JobSearchResponse:
    now = datetime.now(UTC)
    if not settings.job_discovery_enabled:
        return JobSearchResponse(
            jobs=[],
            total=0,
            page=request.page,
            page_size=request.page_size,
            fetched_at=now,
            providers=[
                capability.model_copy(update={"status": "disabled"})
                for capability in provider_capabilities(settings, request.sources, request)[0]
            ],
            external_searches=[],
        )

    capabilities, external_searches = provider_capabilities(
        settings,
        request.sources,
        request,
    )
    try:
        effective_query = (
            request.keywords
            or (" ".join(request.skills) if request.skills else "")
        )
        boards = configured_boards(
            settings,
            request.sources,
            search_query=effective_query,
        )
    except (ValueError, JobSourceConfigurationError):
        boards = []
        capabilities = [
            capability.model_copy(
                update={
                    "status": "error",
                    "supports_live_results": False,
                    "message": "Provider board configuration is invalid.",
                }
            )
            if capability.integration_type == "public_api"
            else capability
            for capability in capabilities
        ]

    provider_errors: dict[str, list[str]] = {}
    raw_listings: list[tuple[str, RawJobListing, datetime]] = []
    provider_fetch_times: list[datetime] = []
    if boards:
        timeout = httpx.Timeout(
            settings.job_discovery_request_timeout_seconds,
            connect=min(settings.job_discovery_request_timeout_seconds, 5),
        )
        semaphore = asyncio.Semaphore(settings.job_discovery_max_concurrency)
        async with client_factory(
            timeout=timeout,
            follow_redirects=False,
            headers={"User-Agent": "AICareerAssistant/1.0 public-job-board-client"},
        ) as client:
            results = await asyncio.gather(
                *[
                    _fetch_board(client, board, request, settings, semaphore)
                    for board in boards
                ],
                return_exceptions=True,
            )
        for result in results:
            if isinstance(result, BaseException):
                logger.warning(
                    "A job source task failed (%s).",
                    type(result).__name__,
                )
                for board in boards:
                    provider_errors.setdefault(board.provider, []).append(
                        "A configured board could not be reached."
                    )
                continue
            board, listings, error, board_fetched_at = result
            provider_fetch_times.append(board_fetched_at)
            if error:
                provider_errors.setdefault(board.provider, []).append(error)
            raw_listings.extend(
                (board.provider, listing, board_fetched_at)
                for listing in listings
            )

    jobs: list[DiscoveredJob] = []
    fetched_at = max(provider_fetch_times, default=datetime.now(UTC))
    for provider, listing, listing_fetched_at in raw_listings:
        normalized = _job_from_raw(
            listing,
            fetched_at=listing_fetched_at,
            provider=provider,
        )
        if normalized is not None and _filter_job(normalized, request):
            jobs.append(normalized)
    jobs = _deduplicate(jobs)
    resume_id = _apply_resume_match(db, user_id, request.resume_id, jobs)

    if request.sort == "newest":
        jobs.sort(key=lambda job: job.posted_at or datetime.min.replace(tzinfo=UTC), reverse=True)
    elif request.sort == "match_score":
        jobs.sort(key=lambda job: job.match_score if job.match_score is not None else -1, reverse=True)
    elif request.sort == "company":
        jobs.sort(key=lambda job: (job.company.casefold(), job.title.casefold()))
    else:
        jobs.sort(
            key=lambda job: (
                job.match_score if job.match_score is not None else -1,
                job.posted_at or datetime.min.replace(tzinfo=UTC),
            ),
            reverse=True,
        )
    total = len(jobs)
    start = (request.page - 1) * request.page_size
    jobs = jobs[start : start + request.page_size]

    if provider_errors:
        capabilities = [
            capability.model_copy(
                update={
                    "status": "error",
                    "supports_live_results": False,
                    "message": "One or more configured boards could not be reached.",
                }
            )
            if capability.provider in provider_errors
            else capability
            for capability in capabilities
        ]
    return JobSearchResponse(
        jobs=jobs,
        total=total,
        page=request.page,
        page_size=request.page_size,
        fetched_at=fetched_at,
        resume_id=resume_id,
        providers=capabilities,
        external_searches=external_searches,
    )


def get_discovery_status(settings: Settings) -> list[ProviderCapability]:
    capabilities, _ = provider_capabilities(settings)
    return capabilities


def save_discovered_job(
    db: Session,
    user: User,
    payload: DiscoveredJobSaveRequest,
) -> tuple[Job, Application]:
    url = str(payload.job_url)
    try:
        canonical_url = canonicalize_job_url(url)
    except ValueError as exc:
        raise JobDiscoveryError(
            422,
            "invalid_provider_job_url",
            "Only HTTPS job URLs from supported public providers can be saved.",
        ) from exc
    provider_hosts = {
        "himalayas": {"himalayas.app"},
        "jobicy": {"jobicy.com"},
        "remotive": {"remotive.com"},
        "arbeitnow": {
            "arbeitnow.com",
            "www.arbeitnow.com",
            "arbeitnow.co.uk",
            "arbeitnow.fr",
            "arbeitnow.de",
            "arbeitnow.es",
            "arbeitnow.nl",
            "arbeitnow.ch",
            "arbeitnow.at",
        },
        "greenhouse": {
            "boards.greenhouse.io",
            "job-boards.greenhouse.io",
        },
        "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
        "ashby": {"jobs.ashbyhq.com"},
    }
    if payload.job_url.host not in provider_hosts[payload.provider]:
        raise JobDiscoveryError(
            422,
            "provider_url_mismatch",
            "The job URL host does not match the selected public provider.",
        )

    db.execute(select(User.id).where(User.id == user.id).with_for_update()).scalar_one()
    existing = None
    if payload.external_job_id:
        existing = db.scalar(
            select(Job).where(
                Job.user_id == user.id,
                Job.provider == payload.provider,
                Job.external_job_id == payload.external_job_id,
            )
        )
    if existing is None:
        for candidate in db.scalars(select(Job).where(Job.user_id == user.id)).all():
            try:
                if candidate.job_url and canonicalize_job_url(candidate.job_url) == canonical_url:
                    existing = candidate
                    break
            except ValueError:
                continue

    if existing is not None:
        existing.title = payload.title
        existing.company = payload.company
        existing.location = payload.location
        if payload.description:
            existing.description = payload.description
        existing.job_url = canonical_url
        if payload.apply_url is not None:
            existing.apply_url = str(payload.apply_url)
        existing.provider = existing.provider or payload.provider
        existing.external_job_id = existing.external_job_id or payload.external_job_id
        existing.source_type = "public_api"
        existing.sources = sorted(set([*(existing.sources or []), *payload.sources, payload.provider]))
        existing.fetched_at = payload.fetched_at or datetime.now(UTC)
        for field in (
            "posted_at",
            "employment_type",
            "experience_level",
            "work_mode",
            "department",
            "team",
            "salary_min",
            "salary_max",
            "salary_currency",
            "salary_period",
        ):
            value = getattr(payload, field)
            if value is not None:
                setattr(existing, field, value)
        if payload.skills:
            existing.skills = payload.skills
        db.commit()
        job, application = ensure_application_tracker(db, user.id, existing.id)
        return job, application

    if not payload.description:
        payload = payload.model_copy(
            update={"description": "Description not provided by the source."}
        )
    return create_saved_job(
        db,
        user,
        payload.model_copy(
            update={
                "job_url": canonical_url,
                "provider": payload.provider,
                "source_type": "public_api",
                "sources": sorted(set([*payload.sources, payload.provider])),
                "fetched_at": payload.fetched_at or datetime.now(UTC),
            }
        ),
    )


def list_discovery_saved_jobs(
    db: Session,
    user_id: int,
    *,
    archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[Job, str | None]], int]:
    statement = (
        select(Job, Application.status)
        .outerjoin(
            Application,
            and_(
                Application.job_id == Job.id,
                Application.user_id == user_id,
            ),
        )
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(archived),
        )
    )
    from sqlalchemy import func

    total = db.scalar(
        select(func.count(Job.id))
        .outerjoin(
            Application,
            and_(
                Application.job_id == Job.id,
                Application.user_id == user_id,
            ),
        )
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(archived),
        )
    ) or 0
    rows = db.execute(
        statement.order_by(Job.created_at.desc(), Job.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [(job, status) for job, status in rows], total

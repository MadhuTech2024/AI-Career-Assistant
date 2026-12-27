import asyncio

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.automation.automation_service import (
    AutomationServiceError,
    discover_jobs,
)
from app.automation.job_normalizer import canonicalize_job_url
from app.core.config import Settings
from app.models import Job, User
from app.schemas.agent import AgentPlan, AgentTask
from app.schemas.automation import AutomationSearchRequest
from app.schemas.job_discovery import DiscoveredJobSaveRequest, JobSearchRequest
from app.services.gemini import analyze_job_match, analyze_resume_text
from app.services.job_discovery import (
    JobDiscoveryError,
    save_discovered_job,
    search_jobs,
)
from app.services.jobs import (
    JobError,
    calculate_match_score,
    get_saved_job,
    list_applications,
    list_saved_jobs,
)
from app.services.resumes import (
    ResumeUploadError,
    get_user_resume_for_analysis,
)

_DEFAULT_DISCOVER_JOBS = discover_jobs

MAX_JOB_RESULTS = 10
MAX_APPLICATION_RESULTS = 20
MAX_AGENT_RESUME_CHARS = 50_000
MAX_AGENT_JOB_DESCRIPTION_CHARS = 20_000


def _infer_work_modes(plan: AgentPlan) -> tuple[list[str], str | None]:
    explicit_mode = plan.work_mode
    location = plan.location
    if location and location.strip().casefold() in {"remote", "anywhere", "work from home", "wfh"}:
        explicit_mode = explicit_mode or "remote"
        location = None
    if explicit_mode:
        return [explicit_mode], location
    combined_keywords = " ".join(plan.keywords).casefold()
    if "remote" in combined_keywords:
        return ["remote"], location
    return [], location


def _run_async_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def automation_discovery_tool(
    db: Session,
    user_id: int,
    plan: AgentPlan,
    settings: Settings,
    resume_id: int | None,
) -> dict[str, object]:
    keywords = plan.keywords
    if not keywords and plan.search_query:
        keywords = [plan.search_query]
    if not keywords:
        raise AgentToolError(
            422,
            "search_keywords_required",
            "Provide at least one job title or role keyword.",
        )

    use_legacy_automation = (
        discover_jobs is not _DEFAULT_DISCOVER_JOBS
        or not getattr(settings, "job_discovery_public_feeds_enabled", False)
    )
    if use_legacy_automation:
        request = AutomationSearchRequest(
            keywords=keywords,
            location=plan.location,
            experience_level=plan.experience_level,
            skills=plan.skills,
            resume_id=resume_id,
            max_results=min(plan.max_results, settings.automation_max_results, 50),
        )
        try:
            return discover_jobs(
                db,
                user_id,
                request,
                settings,
            ).model_dump(mode="json")
        except AutomationServiceError as exc:
            raise AgentToolError(
                exc.status_code,
                exc.code,
                exc.message,
            ) from exc

    work_modes, effective_location = _infer_work_modes(plan)
    max_results = min(plan.max_results, settings.job_discovery_max_page_size, 25)
    search_request = JobSearchRequest(
        keywords=" ".join(keywords),
        location=effective_location,
        skills=plan.skills,
        experience_levels=[plan.experience_level] if plan.experience_level else [],
        work_modes=work_modes,
        resume_id=resume_id,
        page=1,
        page_size=max_results,
        sort="relevant",
    )
    try:
        response = _run_async_coro(search_jobs(db, user_id, search_request, settings))
    except JobDiscoveryError as exc:
        raise AgentToolError(exc.status_code, exc.code, exc.message) from exc

    api_providers = [
        p for p in response.providers if p.integration_type == "public_api"
    ]
    active_providers = [p for p in api_providers if p.status == "active"]
    errored_providers = [p for p in api_providers if p.status == "error"]
    if not active_providers and not errored_providers:
        return {
            "status": "source_unconfigured",
            "discovered_count": 0,
            "filtered_count": 0,
            "saved_count": 0,
            "duplicate_count": 0,
            "results": [],
            "providers": [p.model_dump(mode="json") for p in api_providers],
        }

    user = db.get(User, user_id)
    saved_count = 0
    duplicate_count = 0
    results_out: list[dict[str, object]] = []
    if user is not None:
        for job in response.jobs:
            save_failed = False
            saved_job_id: int | None = None
            is_duplicate = False
            try:
                canonical = canonicalize_job_url(str(job.job_url))
                existing = None
                if job.external_job_id:
                    existing = db.scalar(
                        select(Job).where(
                            Job.user_id == user_id,
                            Job.provider == job.provider,
                            Job.external_job_id == job.external_job_id,
                        )
                    )
                if existing is None:
                    for candidate in db.scalars(select(Job).where(Job.user_id == user_id)).all():
                        try:
                            if candidate.job_url and canonicalize_job_url(candidate.job_url) == canonical:
                                existing = candidate
                                break
                        except ValueError:
                            continue
                is_duplicate = existing is not None
                save_payload = DiscoveredJobSaveRequest(
                    provider=job.provider,
                    external_job_id=job.external_job_id,
                    title=job.title,
                    company=job.company,
                    location=job.location,
                    description=job.description[:12000],
                    job_url=canonical,
                    apply_url=job.apply_url,
                    employment_type=job.employment_type,
                    experience_level=job.experience_level,
                    work_mode=job.work_mode,
                    department=job.department,
                    team=job.team,
                    skills=job.skills[:50],
                    salary_min=job.salary_min,
                    salary_max=job.salary_max,
                    salary_currency=job.salary_currency,
                    salary_period=job.salary_period,
                    posted_at=job.posted_at,
                    application_deadline=job.application_deadline,
                    sources=job.sources,
                    fetched_at=job.fetched_at,
                )
                saved_job, _ = save_discovered_job(db, user, save_payload)
                saved_job_id = saved_job.id
                if is_duplicate:
                    duplicate_count += 1
                else:
                    saved_count += 1
            except Exception:
                db.rollback()
                save_failed = True
            results_out.append(
                {
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "work_mode": job.work_mode,
                    "provider": job.provider,
                    "job_url": str(job.job_url),
                    "posted_at": job.posted_at.isoformat() if job.posted_at else None,
                    "saved_job_id": saved_job_id,
                    "duplicate": is_duplicate,
                    "save_failed": save_failed,
                    "match_score": job.match_score,
                    "matching_skills": job.matching_skills,
                    "missing_skills": job.missing_skills,
                    "match_explanation": job.match_explanation,
                }
            )

    if errored_providers and not active_providers and response.total == 0:
        status_value = "failed"
    elif errored_providers and active_providers:
        status_value = "partial"
    else:
        status_value = "completed"

    return {
        "status": status_value,
        "discovered_count": response.total,
        "filtered_count": len(response.jobs),
        "saved_count": saved_count,
        "duplicate_count": duplicate_count,
        "results": results_out,
        "providers": [p.model_dump(mode="json") for p in api_providers],
    }


class AgentToolError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def resume_analysis_tool(
    db: Session,
    user_id: int,
    resume_id: int | None,
    settings: Settings,
) -> dict[str, object]:
    if resume_id is None:
        raise AgentToolError(
            422,
            "resume_id_required",
            "Select a resume before requesting resume analysis.",
        )
    try:
        resume, extraction = get_user_resume_for_analysis(
            db,
            user_id,
            resume_id,
            settings,
        )
    except ResumeUploadError as exc:
        raise AgentToolError(exc.status_code, exc.code, exc.message) from exc
    if len(extraction.text) > MAX_AGENT_RESUME_CHARS:
        raise AgentToolError(
            413,
            "agent_input_too_large",
            "The selected resume exceeds the assistant's analysis limit.",
        )
    analysis = analyze_resume_text(extraction.text, settings)
    return {"resume_id": resume.id, "analysis": analysis.model_dump()}


def job_discovery_tool(
    db: Session,
    user_id: int,
    query: str | None,
) -> dict[str, object]:
    jobs, total = list_saved_jobs(
        db,
        user_id,
        q=query or None,
        limit=MAX_JOB_RESULTS,
    )
    return {
        "total": total,
        "jobs": [
            {
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "application_status": application_status,
                "description_preview": job.description[:400],
                "job_url": job.job_url,
            }
            for job, application_status in jobs
        ],
    }


def resume_matching_tool(
    db: Session,
    user_id: int,
    resume_id: int | None,
    job_id: int | None,
    settings: Settings,
) -> dict[str, object]:
    if resume_id is None or job_id is None:
        raise AgentToolError(
            422,
            "resume_and_job_required",
            "Select both a resume and a saved job before requesting a match.",
        )
    try:
        job, _ = get_saved_job(db, user_id, job_id)
        resume, extraction = get_user_resume_for_analysis(
            db,
            user_id,
            resume_id,
            settings,
        )
    except (JobError, ResumeUploadError) as exc:
        raise AgentToolError(exc.status_code, exc.code, exc.message) from exc
    if len(extraction.text) > MAX_AGENT_RESUME_CHARS:
        raise AgentToolError(
            413,
            "agent_input_too_large",
            "The selected resume exceeds the assistant's matching limit.",
        )
    if len(job.description) > MAX_AGENT_JOB_DESCRIPTION_CHARS:
        raise AgentToolError(
            413,
            "agent_input_too_large",
            "The selected job description exceeds the assistant's matching limit.",
        )

    assessment = analyze_job_match(
        extraction.text,
        job.description,
        settings,
    )
    return {
        "job_id": job.id,
        "resume_id": resume.id,
        **assessment.model_dump(),
        "match_score": calculate_match_score(assessment),
        "score_method": (
            "70% required-skill coverage + 30% experience relevance."
        ),
    }


def career_recommendation_tool(
    db: Session,
    user_id: int,
    resume_id: int | None,
    settings: Settings,
) -> dict[str, object]:
    result = resume_analysis_tool(db, user_id, resume_id, settings)
    analysis = result["analysis"]
    if not isinstance(analysis, dict):
        raise AgentToolError(
            502,
            "invalid_tool_result",
            "Career recommendations could not be prepared.",
        )
    return {
        "resume_id": result["resume_id"],
        "suggested_job_roles": analysis["suggested_job_roles"],
        "strengths": analysis["strengths"],
        "improvement_recommendations": analysis["improvement_recommendations"],
    }


def application_tracking_tool(db: Session, user_id: int) -> dict[str, object]:
    applications = list_applications(
        db,
        user_id,
        limit=MAX_APPLICATION_RESULTS,
    )
    return {
        "total_returned": len(applications),
        "applications": [
            {
                "id": application.id,
                "job_id": application.job_id,
                "status": application.status,
                "updated_at": application.updated_at.isoformat(),
                "job": {
                    "title": application.job.title,
                    "company": application.job.company,
                    "location": application.job.location,
                },
            }
            for application in applications
        ],
    }


def execute_agent_tool(
    task: AgentTask,
    plan: AgentPlan,
    db: Session,
    user_id: int,
    request_resume_id: int | None,
    request_job_id: int | None,
    settings: Settings,
) -> dict[str, object]:
    if task == "resume_analysis":
        return resume_analysis_tool(db, user_id, request_resume_id, settings)
    if task == "job_discovery":
        return automation_discovery_tool(
            db,
            user_id,
            plan,
            settings,
            request_resume_id,
        )
    if task == "saved_job_search":
        return job_discovery_tool(db, user_id, plan.search_query)
    if task == "resume_matching":
        return resume_matching_tool(
            db,
            user_id,
            request_resume_id,
            request_job_id,
            settings,
        )
    if task == "career_recommendation":
        return career_recommendation_tool(db, user_id, request_resume_id, settings)
    if task == "application_tracking":
        return application_tracking_tool(db, user_id)
    raise AgentToolError(
        422,
        "unsupported_agent_task",
        "The requested assistant action is not available.",
    )

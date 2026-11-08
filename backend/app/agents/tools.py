from sqlalchemy.orm import Session

from app.automation.automation_service import (
    AutomationServiceError,
    discover_jobs,
)
from app.core.config import Settings
from app.schemas.agent import AgentPlan, AgentTask
from app.schemas.automation import AutomationSearchRequest
from app.services.gemini import analyze_job_match, analyze_resume_text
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

MAX_JOB_RESULTS = 10
MAX_APPLICATION_RESULTS = 20
MAX_AGENT_RESUME_CHARS = 50_000
MAX_AGENT_JOB_DESCRIPTION_CHARS = 20_000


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

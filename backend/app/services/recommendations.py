from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Job
from app.schemas.recommendations import (
    JobRecommendation,
    JobRecommendationsResponse,
)
from app.services.gemini import analyze_job_match
from app.services.jobs import calculate_match_score, list_saved_jobs
from app.services.resumes import (
    ResumeUploadError,
    get_primary_resume,
    get_user_resume,
)

SCORE_METHOD = (
    "70% required-skill coverage + 30% experience relevance; "
    "both inputs are rated from 0 to 100 and rounded to the nearest integer."
)


def build_job_recommendations(
    db: Session,
    user_id: int,
    settings: Settings,
    *,
    resume_id: int | None,
    limit: int,
    offset: int,
) -> JobRecommendationsResponse:
    if resume_id is None:
        primary_resume = get_primary_resume(db, user_id)
        if primary_resume is None:
            raise ResumeUploadError(
                404,
                "resume_not_found",
                "Upload a resume before requesting job recommendations.",
            )
        resume_id = primary_resume.id

    resume, extraction = get_user_resume(
        db,
        user_id,
        resume_id,
        settings,
    )
    if extraction.status != "extracted":
        raise ResumeUploadError(
            422,
            "empty_resume_text",
            "This resume has no extractable text for job recommendations.",
        )

    jobs, total_jobs = list_saved_jobs(
        db,
        user_id,
        limit=limit,
        offset=offset,
    )
    recommendations: list[JobRecommendation] = []
    skipped_jobs = 0

    for job, application_status in jobs:
        if (
            not isinstance(job, Job)
            or not isinstance(job.title, str)
            or not job.title.strip()
            or not isinstance(job.company, str)
            or not job.company.strip()
            or not isinstance(job.description, str)
        ):
            skipped_jobs += 1
            continue
        if not job.description.strip():
            skipped_jobs += 1
            continue

        assessment = analyze_job_match(
            extraction.text,
            job.description,
            settings,
        )
        matching_skill_count = len(assessment.matching_skills)
        explanation = (
            f"The resume explicitly shows {matching_skill_count} "
            f"job-relevant skill(s); experience relevance was assessed at "
            f"{assessment.experience_relevance}/100."
        )
        learning_suggestions = [
            (
                f"Consider focused practice or a project using {skill}. "
                "This skill was not detected in the available resume data; "
                "that does not establish that you lack it."
            )
            for skill in assessment.missing_skills
        ]
        recommendations.append(
            JobRecommendation(
                **assessment.model_dump(),
                job_id=job.id,
                title=job.title,
                company=job.company,
                location=job.location,
                job_url=job.job_url,
                created_at=job.created_at,
                application_status=application_status,
                match_score=calculate_match_score(assessment),
                score_method=SCORE_METHOD,
                explanation=explanation,
                learning_suggestions=learning_suggestions,
            )
        )

    recommendations.sort(
        key=lambda item: (-item.match_score, item.title.casefold(), item.job_id)
    )
    next_offset = offset + len(jobs)
    return JobRecommendationsResponse(
        resume_id=resume.id,
        resume_file_name=resume.file_name,
        total_jobs=total_jobs,
        jobs_evaluated=len(recommendations),
        skipped_jobs=skipped_jobs,
        offset=offset,
        limit=limit,
        has_more=next_offset < total_jobs,
        recommendations=recommendations,
    )

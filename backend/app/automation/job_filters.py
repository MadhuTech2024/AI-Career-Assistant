from app.schemas.automation import AutomationJobResult, AutomationSearchRequest
from app.automation.job_normalizer import normalize_experience_level


def filter_job(
    job: AutomationJobResult,
    criteria: AutomationSearchRequest,
) -> tuple[bool, list[str]]:
    title = job.title.casefold()
    if not any(keyword.casefold() in title for keyword in criteria.keywords):
        return False, []
    if criteria.location and (
        job.location is None
        or criteria.location.casefold() not in job.location.casefold()
    ):
        return False, []

    matched_skills = [
        skill
        for skill in criteria.skills
        if skill.casefold()
        in f"{job.title} {job.description}".casefold()
    ]
    if criteria.skills and not matched_skills:
        return False, []

    if criteria.experience_level:
        expected = normalize_experience_level(criteria.experience_level)
        actual = normalize_experience_level(job.experience_level)
        if expected is None or actual != expected:
            return False, matched_skills

    job.matched_skills = matched_skills
    return True, matched_skills

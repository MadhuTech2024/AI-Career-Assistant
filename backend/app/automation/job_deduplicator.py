from collections.abc import Iterable

from app.automation.job_normalizer import canonicalize_job_url, clean_text
from app.schemas.automation import AutomationJobResult


def same_job(
    *,
    left_url: str | None,
    left_title: str,
    left_company: str,
    left_location: str | None,
    right_url: str | None,
    right_title: str,
    right_company: str,
    right_location: str | None,
) -> bool:
    if left_url and right_url:
        try:
            return canonicalize_job_url(left_url) == canonicalize_job_url(right_url)
        except ValueError:
            pass
    return (
        clean_text(left_company).casefold(),
        clean_text(left_title).casefold(),
        clean_text(left_location or "").casefold(),
    ) == (
        clean_text(right_company).casefold(),
        clean_text(right_title).casefold(),
        clean_text(right_location or "").casefold(),
    )


def deduplicate_jobs(
    jobs: Iterable[AutomationJobResult],
) -> tuple[list[AutomationJobResult], int]:
    unique: list[AutomationJobResult] = []
    duplicates = 0
    for job in jobs:
        if any(
            same_job(
                left_url=str(existing.job_url),
                left_title=existing.title,
                left_company=existing.company,
                left_location=existing.location,
                right_url=str(job.job_url),
                right_title=job.title,
                right_company=job.company,
                right_location=job.location,
            )
            for existing in unique
        ):
            duplicates += 1
            continue
        unique.append(job)
    return unique, duplicates

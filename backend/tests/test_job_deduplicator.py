from app.automation.job_deduplicator import deduplicate_jobs, same_job
from app.schemas.automation import AutomationJobResult


def _job(url: str, *, title: str = "Python Developer") -> AutomationJobResult:
    return AutomationJobResult(
        title=title,
        company="Example",
        location="Remote",
        description="Python",
        job_url=url,
        source="Greenhouse",
    )


def test_deduplicates_by_canonical_url_and_tracking_parameters() -> None:
    unique, duplicate_count = deduplicate_jobs(
        [
            _job("https://boards.greenhouse.io/acme/jobs/1?utm_source=one"),
            _job("https://www.boards.greenhouse.io/acme/jobs/1#apply"),
            _job("https://boards.greenhouse.io/acme/jobs/2"),
        ]
    )

    assert len(unique) == 2
    assert duplicate_count == 1


def test_falls_back_to_normalized_company_title_and_location() -> None:
    assert same_job(
        left_url=None,
        left_title=" Python   Developer ",
        left_company="Example ",
        left_location=" Remote",
        right_url="https://boards.greenhouse.io/acme/jobs/2",
        right_title="Python Developer",
        right_company="Example",
        right_location="Remote ",
    )

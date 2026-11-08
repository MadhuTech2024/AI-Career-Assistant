import pytest

from app.automation.job_normalizer import (
    RawJobListing,
    canonicalize_job_url,
    normalize_job,
)


def test_normalizes_text_html_optional_fields_and_url() -> None:
    job = normalize_job(
        RawJobListing(
            title="  Python   Developer ",
            company="Example <b>Labs</b>",
            location=" Hyderabad ",
            description=(
                "<p>Build services</p><script>do not include me</script>"
            ),
            job_url=(
                "https://www.boards.greenhouse.io/acme/jobs/10"
                "?utm_source=mail#apply"
            ),
            source="Greenhouse",
            source_job_id=10,
            experience_level="Fresher",
            required_skills=["Python", " SQL ", "python"],
        )
    )

    assert job is not None
    assert job.title == "Python Developer"
    assert job.company == "Example Labs"
    assert job.location == "Hyderabad"
    assert job.description == "Build services"
    assert str(job.job_url) == "https://boards.greenhouse.io/acme/jobs/10"
    assert job.experience_level == "Fresher"
    assert job.required_skills == ["Python", "SQL"]


def test_missing_optional_fields_are_safe_and_description_is_bounded() -> None:
    job = normalize_job(
        RawJobListing(
            title="Engineer",
            company="Example",
            description="x" * 100,
            job_url="https://jobs.lever.co/example/123",
            source="Lever",
        ),
        description_limit=24,
    )

    assert job is not None
    assert job.location is None
    assert job.employment_type is None
    assert job.experience_level is None
    assert job.required_skills == []
    assert job.description == "x" * 24


@pytest.mark.parametrize(
    "url",
    [
        "http://boards.greenhouse.io/acme/jobs/1",
        "https://evilgreenhouse.io/acme/jobs/1",
        "https://user:pass@jobs.lever.co/acme/1",
        "https://jobs.lever.co:8443/acme/1",
    ],
)
def test_rejects_unapproved_or_unsafe_job_urls(url: str) -> None:
    assert normalize_job(
        RawJobListing(
            title="Engineer",
            company="Example",
            job_url=url,
            source="Greenhouse",
        )
    ) is None


def test_canonicalizes_tracking_parameters_and_query_order() -> None:
    canonical = canonicalize_job_url(
        "https://www.jobs.lever.co/acme/123?utm_source=email&team=platform&ref=home#apply"
    )

    assert canonical == "https://jobs.lever.co/acme/123?team=platform"

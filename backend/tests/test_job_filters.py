from app.automation.job_filters import filter_job
from app.schemas.automation import AutomationJobResult, AutomationSearchRequest


def _job(**overrides) -> AutomationJobResult:
    values = {
        "title": "Python Developer",
        "company": "Example",
        "location": "Hyderabad",
        "description": "Python, SQL and React development for an entry-level role.",
        "job_url": "https://boards.greenhouse.io/example/jobs/1",
        "source": "Greenhouse",
        "experience_level": "Entry-level",
    }
    values.update(overrides)
    return AutomationJobResult(**values)


def test_filters_by_title_location_skill_and_experience() -> None:
    criteria = AutomationSearchRequest(
        keywords=["Python Developer"],
        location="Hyderabad",
        experience_level="Fresher",
        skills=["Python", "React"],
    )

    passed, matched = filter_job(_job(experience_level="Fresher"), criteria)

    assert passed is True
    assert matched == ["Python", "React"]


def test_filters_reject_missing_skill_location_and_experience_evidence() -> None:
    criteria = AutomationSearchRequest(
        keywords=["Python"],
        location="Hyderabad",
        experience_level="Fresher",
        skills=["Rust"],
    )

    passed, matched = filter_job(_job(), criteria)

    assert passed is False
    assert matched == []


def test_unknown_experience_level_is_not_assumed() -> None:
    criteria = AutomationSearchRequest(
        keywords=["Python"],
        experience_level="Senior",
    )

    passed, _ = filter_job(_job(experience_level=None), criteria)

    assert passed is False

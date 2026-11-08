from typing import Any

from playwright.sync_api import Page

from app.automation.job_normalizer import RawJobListing


def _text(mapping: dict[str, Any], key: str) -> object:
    return mapping.get(key)


def _greenhouse_metadata(job: dict[str, Any]) -> dict[str, object]:
    metadata: dict[str, object] = {}
    values = job.get("metadata")
    if not isinstance(values, list):
        return metadata
    for item in values:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        value = item.get("value")
        if isinstance(name, str) and value is not None:
            metadata[name.casefold().strip()] = value
    return metadata


def extract_greenhouse_jobs(
    payload: object,
    *,
    company: str,
    board_name: str,
) -> list[RawJobListing]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        return []
    listings: list[RawJobListing] = []
    for item in payload["jobs"]:
        if not isinstance(item, dict):
            continue
        location = item.get("location")
        metadata = _greenhouse_metadata(item)
        departments = item.get("departments")
        department = (
            departments[0].get("name")
            if isinstance(departments, list)
            and departments
            and isinstance(departments[0], dict)
            else None
        )
        listings.append(
            RawJobListing(
                title=_text(item, "title"),
                company=company,
                location=location.get("name") if isinstance(location, dict) else None,
                description=_text(item, "content"),
                job_url=_text(item, "absolute_url"),
                source="Greenhouse",
                source_job_id=_text(item, "id"),
                employment_type=metadata.get("employment type")
                or metadata.get("employment_type"),
                experience_level=metadata.get("experience level")
                or metadata.get("experience_level")
                or metadata.get("level"),
                required_skills=metadata.get("required skills")
                or metadata.get("skills"),
                department=department,
            )
        )
    return listings


def _lever_categories(item: dict[str, Any]) -> dict[str, object]:
    categories = item.get("categories")
    return categories if isinstance(categories, dict) else {}


def _lever_required_skills(item: dict[str, Any]) -> list[str]:
    lists = item.get("lists")
    if not isinstance(lists, list):
        return []
    for section in lists:
        if not isinstance(section, dict):
            continue
        heading = str(section.get("text", "")).casefold()
        if "skill" not in heading and "requirement" not in heading:
            continue
        content = section.get("content")
        if isinstance(content, list):
            return [value for value in content if isinstance(value, str)]
        if isinstance(content, str):
            return [content]
    return []


def extract_lever_jobs(
    payload: object,
    *,
    company: str,
    site_name: str,
) -> list[RawJobListing]:
    if not isinstance(payload, list):
        return []
    listings: list[RawJobListing] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        categories = _lever_categories(item)
        listings.append(
            RawJobListing(
                title=_text(item, "text"),
                company=company,
                location=categories.get("location"),
                description=_text(item, "descriptionPlain")
                or _text(item, "description"),
                job_url=_text(item, "hostedUrl"),
                source="Lever",
                source_job_id=_text(item, "id"),
                employment_type=categories.get("commitment"),
                experience_level=categories.get("level"),
                required_skills=_lever_required_skills(item),
                department=categories.get("department"),
                team=categories.get("team"),
            )
        )
    return listings


def extract_fixture_jobs(page: Page) -> list[RawJobListing]:
    listings: list[RawJobListing] = []
    cards = page.locator("[data-job-card]")
    for index in range(cards.count()):
        card = cards.nth(index)

        def inner_text(selector: str) -> str | None:
            locator = card.locator(selector)
            return locator.inner_text() if locator.count() else None

        link = card.locator("[data-job-url]")
        listings.append(
            RawJobListing(
                title=inner_text("[data-job-title]"),
                company=inner_text("[data-job-company]"),
                location=inner_text("[data-job-location]"),
                description=inner_text("[data-job-description]"),
                job_url=link.get_attribute("href") if link.count() else None,
                source="HTML fixture",
                source_job_id=card.get_attribute("data-job-id"),
                employment_type=inner_text("[data-job-employment-type]"),
                experience_level=inner_text("[data-job-experience-level]"),
            )
        )
    return listings

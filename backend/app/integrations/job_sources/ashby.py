from urllib.parse import quote

import httpx

from app.automation.job_normalizer import RawJobListing
from app.integrations.job_sources.base import JobBoard, fetch_provider_json


class AshbyProvider:
    provider = "ashby"
    display_name = "Ashby"
    api_host = "api.ashbyhq.com"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        name = quote(board.board_name, safe="")
        payload = await fetch_provider_json(
            client,
            f"https://{self.api_host}/posting-api/job-board/{name}?includeCompensation=true",
            timeout=timeout,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            return []
        results: list[RawJobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict) or item.get("isListed") is False:
                continue
            location = item.get("location")
            secondary = item.get("secondaryLocations")
            locations = [location] if isinstance(location, str) and location else []
            if isinstance(secondary, list):
                locations.extend(
                    entry.get("location")
                    for entry in secondary
                    if isinstance(entry, dict)
                    and isinstance(entry.get("location"), str)
                    and entry["location"]
                )
            workplace = item.get("workplaceType")
            if not workplace and item.get("isRemote") is True:
                workplace = "remote"
            compensation = item.get("compensation")
            compensation = compensation if isinstance(compensation, dict) else {}
            components = compensation.get("summaryComponents")
            components = components if isinstance(components, list) else []
            salary = next(
                (
                    component
                    for component in components
                    if isinstance(component, dict)
                    and component.get("compensationType") == "Salary"
                ),
                {},
            )
            results.append(
                RawJobListing(
                    title=item.get("title"),
                    company=board.company_name,
                    location=", ".join(locations) or None,
                    description=item.get("descriptionPlain")
                    or item.get("descriptionHtml")
                    or "",
                    job_url=item.get("jobUrl"),
                    source="Ashby",
                    employment_type=item.get("employmentType"),
                    experience_level=item.get("level"),
                    posted_at=item.get("publishedAt"),
                    apply_url=item.get("applyUrl"),
                    work_mode=workplace,
                    department=item.get("department"),
                    team=item.get("team"),
                    salary_min=salary.get("minValue"),
                    salary_max=salary.get("maxValue"),
                    salary_currency=salary.get("currencyCode"),
                    salary_period=salary.get("interval"),
                )
            )
        return results

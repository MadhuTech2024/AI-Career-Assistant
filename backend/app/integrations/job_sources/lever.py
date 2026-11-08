from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from app.automation.job_normalizer import RawJobListing
from app.integrations.job_sources.base import JobBoard, fetch_provider_json


def _created_at(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


class LeverProvider:
    provider = "lever"
    display_name = "Lever"
    api_host = "api.lever.co"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        host = board.api_host
        site = quote(board.board_name, safe="")
        payload = await fetch_provider_json(
            client,
            f"https://{host}/v0/postings/{site}?mode=json",
            timeout=timeout,
        )
        if not isinstance(payload, list):
            return []
        results: list[RawJobListing] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            categories = item.get("categories")
            categories = categories if isinstance(categories, dict) else {}
            lists = item.get("lists")
            skills: list[str] = []
            if isinstance(lists, list):
                for section in lists:
                    if not isinstance(section, dict):
                        continue
                    heading = str(section.get("text", "")).casefold()
                    if "skill" in heading or "requirement" in heading:
                        content = section.get("content")
                        if isinstance(content, list):
                            skills = [value for value in content if isinstance(value, str)]
                        elif isinstance(content, str):
                            skills = [content]
                        break
            workplace = item.get("workplaceType") or categories.get("workplaceType")
            results.append(
                RawJobListing(
                    title=item.get("text"),
                    company=board.company_name,
                    location=categories.get("location"),
                    description=item.get("descriptionPlain")
                    or item.get("description")
                    or "",
                    job_url=item.get("hostedUrl"),
                    source="Lever",
                    source_job_id=item.get("id"),
                    employment_type=categories.get("commitment"),
                    experience_level=categories.get("level"),
                    required_skills=skills,
                    posted_at=_created_at(item.get("createdAt")),
                    apply_url=item.get("applyUrl"),
                    work_mode=workplace,
                )
            )
        return results

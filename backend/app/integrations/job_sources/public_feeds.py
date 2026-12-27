from __future__ import annotations

from urllib.parse import urlencode

import httpx

from app.automation.job_normalizer import RawJobListing
from app.integrations.job_sources.base import (
    JobBoard,
    JobSourceError,
    fetch_provider_json,
)

JOBICY_INDUSTRY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("design", ("product design", "designer", "ux", "ui/ux", "ui ", "ui-", "figma", "visual design", "interaction design")),
    ("data", ("data analyst", "data scientist", "data engineer", "analytics", "machine learning", "ai/ml", "ai engineer")),
    ("product", ("product manager", "product owner", "product management")),
    ("marketing", ("marketing", "seo", "growth", "content strategist", "social media")),
    ("sales", ("sales", "account executive", "business development")),
    ("dev", ("developer", "engineer", "software", "backend", "frontend", "full stack", "fullstack", "python", "react", "java", "devops", "sre")),
    ("supporting", ("customer support", "customer success", "support specialist")),
    ("hr", ("recruiter", "talent", "human resources", "people ops")),
    ("finance", ("accountant", "finance", "financial analyst", "bookkeeper")),
)


def _infer_jobicy_industry(query: str) -> str | None:
    normalized = query.casefold().strip()
    if not normalized:
        return None
    for industry, terms in JOBICY_INDUSTRY_KEYWORDS:
        if any(term in normalized for term in terms):
            return industry
    return None


def _normalize_location_list(value: object) -> str | None:
    if isinstance(value, list):
        items = [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
        if items:
            return f"Remote ({', '.join(items[:4])})" if len(items) <= 4 else f"Remote ({', '.join(items[:3])}, +{len(items) - 3} more)"
    if isinstance(value, str) and value.strip():
        cleaned = value.strip()
        if "remote" in cleaned.casefold():
            return cleaned
        return f"Remote ({cleaned})"
    return "Remote"


class HimalayasProvider:
    provider = "himalayas"
    display_name = "Himalayas"
    api_host = "himalayas.app"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        query = (board.search_query or "").strip()
        if query:
            url = f"https://{self.api_host}/jobs/api/search?{urlencode({'q': query, 'limit': 25})}"
        else:
            url = f"https://{self.api_host}/jobs/api?limit=25"
        payload = await fetch_provider_json(client, url, timeout=timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise JobSourceError(
                "invalid_provider_response",
                "Himalayas returned an unexpected response format.",
            )
        listings: list[RawJobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                continue
            raw_url = item.get("applicationLink") or item.get("guid")
            guid = item.get("guid")
            source_id = str(guid).strip() if guid else None
            seniority = item.get("seniority")
            if isinstance(seniority, list):
                seniority = seniority[0] if seniority else None
            categories = item.get("categories")
            skills = (
                [c for c in categories if isinstance(c, str) and c.strip()]
                if isinstance(categories, list)
                else []
            )
            listings.append(
                RawJobListing(
                    title=item.get("title"),
                    company=item.get("companyName"),
                    location=_normalize_location_list(item.get("locationRestrictions")),
                    description=item.get("description") or item.get("excerpt") or "",
                    job_url=raw_url,
                    apply_url=item.get("applicationLink"),
                    source=self.display_name,
                    source_job_id=source_id[:100] if source_id else None,
                    employment_type=item.get("employmentType"),
                    experience_level=seniority,
                    work_mode="remote",
                    required_skills=skills,
                    posted_at=item.get("pubDate"),
                    application_deadline=item.get("expiryDate"),
                    salary_min=item.get("minSalary"),
                    salary_max=item.get("maxSalary"),
                    salary_currency=item.get("currency"),
                    salary_period=item.get("salaryPeriod"),
                )
            )
        return listings


class JobicyProvider:
    provider = "jobicy"
    display_name = "Jobicy"
    api_host = "jobicy.com"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        params: dict[str, object] = {"count": 50}
        industry = _infer_jobicy_industry(board.search_query or "")
        if industry:
            params["industry"] = industry
        url = f"https://{self.api_host}/api/v2/remote-jobs?{urlencode(params)}"
        payload = await fetch_provider_json(client, url, timeout=timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise JobSourceError(
                "invalid_provider_response",
                "Jobicy returned an unexpected response format.",
            )
        listings: list[RawJobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                continue
            job_type = item.get("jobType")
            if isinstance(job_type, list):
                job_type = job_type[0] if job_type else None
            job_id = item.get("id")
            listings.append(
                RawJobListing(
                    title=item.get("jobTitle"),
                    company=item.get("companyName"),
                    location=_normalize_location_list(item.get("jobGeo")),
                    description=item.get("jobDescription") or item.get("jobExcerpt") or "",
                    job_url=item.get("url"),
                    apply_url=item.get("url"),
                    source=self.display_name,
                    source_job_id=str(job_id) if job_id is not None else None,
                    employment_type=job_type,
                    experience_level=item.get("jobLevel"),
                    work_mode="remote",
                    posted_at=item.get("pubDate"),
                    salary_min=item.get("annualSalaryMin"),
                    salary_max=item.get("annualSalaryMax"),
                    salary_currency=item.get("salaryCurrency"),
                    salary_period="year" if item.get("annualSalaryMin") or item.get("annualSalaryMax") else None,
                    department=item.get("jobIndustry")[0]
                    if isinstance(item.get("jobIndustry"), list) and item.get("jobIndustry")
                    else None,
                )
            )
        return listings


class RemotiveProvider:
    provider = "remotive"
    display_name = "Remotive"
    api_host = "remotive.com"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        params: dict[str, object] = {"limit": 50}
        query = (board.search_query or "").strip()
        if query:
            params["search"] = query
        url = f"https://{self.api_host}/api/remote-jobs?{urlencode(params)}"
        payload = await fetch_provider_json(client, url, timeout=timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise JobSourceError(
                "invalid_provider_response",
                "Remotive returned an unexpected response format.",
            )
        listings: list[RawJobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                continue
            job_id = item.get("id")
            tags = item.get("tags")
            skills = (
                [t for t in tags if isinstance(t, str) and t.strip()]
                if isinstance(tags, list)
                else []
            )
            listings.append(
                RawJobListing(
                    title=item.get("title"),
                    company=item.get("company_name"),
                    location=_normalize_location_list(item.get("candidate_required_location")),
                    description=item.get("description") or "",
                    job_url=item.get("url"),
                    apply_url=item.get("url"),
                    source=self.display_name,
                    source_job_id=str(job_id) if job_id is not None else None,
                    employment_type=item.get("job_type"),
                    work_mode="remote",
                    required_skills=skills,
                    posted_at=item.get("publication_date"),
                    department=item.get("category"),
                )
            )
        return listings


class ArbeitnowProvider:
    provider = "arbeitnow"
    display_name = "Arbeitnow"
    api_host = "www.arbeitnow.com"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        del board
        url = f"https://{self.api_host}/api/job-board-api"
        payload = await fetch_provider_json(client, url, timeout=timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise JobSourceError(
                "invalid_provider_response",
                "Arbeitnow returned an unexpected response format.",
            )
        listings: list[RawJobListing] = []
        for item in payload["data"]:
            if not isinstance(item, dict):
                continue
            is_remote = bool(item.get("remote"))
            tags = item.get("tags")
            skills = (
                [t for t in tags if isinstance(t, str) and t.strip()]
                if isinstance(tags, list)
                else []
            )
            job_types = item.get("job_types")
            employment_type = (
                job_types[0]
                if isinstance(job_types, list) and job_types and isinstance(job_types[0], str)
                else None
            )
            raw_location = item.get("location")
            location_str = (
                raw_location.strip()
                if isinstance(raw_location, str) and raw_location.strip()
                else ("Remote" if is_remote else None)
            )
            if is_remote and location_str and "remote" not in location_str.casefold():
                location_str = f"Remote ({location_str})"
            slug = item.get("slug")
            listings.append(
                RawJobListing(
                    title=item.get("title"),
                    company=item.get("company_name"),
                    location=location_str,
                    description=item.get("description") or "",
                    job_url=item.get("url"),
                    apply_url=item.get("url"),
                    source=self.display_name,
                    source_job_id=str(slug)[:100] if slug else None,
                    employment_type=employment_type,
                    work_mode="remote" if is_remote else "onsite",
                    required_skills=skills,
                    posted_at=item.get("created_at"),
                )
            )
        return listings

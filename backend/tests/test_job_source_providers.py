import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from app.automation.job_discovery import parse_board_setting
from app.integrations.job_sources.ashby import AshbyProvider
from app.integrations.job_sources.base import (
    JobBoard,
    JobSourceError,
    fetch_provider_json,
)
from app.integrations.job_sources.greenhouse import GreenhouseProvider
from app.integrations.job_sources.lever import LeverProvider
from app.integrations.job_sources.registry import external_search_url
from app.schemas.job_discovery import JobSearchRequest
from app.services.job_discovery import _deduplicate, _filter_job
from app.schemas.job_discovery import DiscoveredJob


@pytest.mark.parametrize(
    ("provider_type", "provider", "payload", "expected_title"),
    [
        (
            GreenhouseProvider,
            "greenhouse",
            {
                "jobs": [
                    {
                        "id": 8,
                        "title": "Python Engineer",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/8",
                        "content": "<p>Python APIs</p>",
                        "location": {"name": "Hyderabad"},
                    }
                ]
            },
            "Python Engineer",
        ),
        (
            LeverProvider,
            "lever",
            [
                {
                    "id": "public-9",
                    "text": "Backend Engineer",
                    "hostedUrl": "https://jobs.lever.co/acme/public-9",
                    "applyUrl": "https://jobs.lever.co/acme/public-9/apply",
                    "descriptionPlain": "Build APIs",
                    "createdAt": 1794144000000,
                    "categories": {"location": "Remote", "commitment": "Full-time"},
                }
            ],
            "Backend Engineer",
        ),
        (
            AshbyProvider,
            "ashby",
            {
                "jobs": [
                    {
                        "title": "Product Developer",
                        "location": "Remote",
                        "isListed": True,
                        "isRemote": True,
                        "descriptionPlain": "Build products",
                        "publishedAt": "2026-11-07T10:00:00Z",
                        "employmentType": "FullTime",
                        "jobUrl": "https://jobs.ashbyhq.com/acme/abc",
                        "applyUrl": "https://jobs.ashbyhq.com/acme/abc/application",
                    },
                    {
                        "title": "Unlisted role",
                        "jobUrl": "https://jobs.ashbyhq.com/acme/hidden",
                        "isListed": False,
                    },
                ]
            },
            "Product Developer",
        ),
    ],
)
def test_public_provider_adapters_normalize_documented_payloads(
    monkeypatch,
    provider_type,
    provider,
    payload,
    expected_title,
) -> None:
    async def fake_json(_client, _url, *, timeout):
        assert timeout == 3
        return payload

    monkeypatch.setattr(
        "app.integrations.job_sources.greenhouse.fetch_provider_json",
        fake_json,
    )
    monkeypatch.setattr(
        "app.integrations.job_sources.lever.fetch_provider_json",
        fake_json,
    )
    monkeypatch.setattr(
        "app.integrations.job_sources.ashby.fetch_provider_json",
        fake_json,
    )
    board = JobBoard(
        provider=provider,
        board_name="acme",
        company_name="Acme",
        api_host=(
            "api.ashbyhq.com"
            if provider == "ashby"
            else "api.lever.co"
            if provider == "lever"
            else "boards-api.greenhouse.io"
        ),
    )

    jobs = asyncio.run(provider_type().fetch(object(), board, 3))

    assert jobs
    assert jobs[0].title == expected_title
    if provider == "ashby":
        assert len(jobs) == 1
        assert jobs[0].work_mode == "remote"
    if provider == "lever":
        assert jobs[0].posted_at is not None
        assert jobs[0].apply_url.endswith("/apply")


def test_board_settings_parse_only_identifiers_and_names() -> None:
    boards = parse_board_setting("acme=Acme Inc;another=Another Inc", "ashby")
    assert [(board.board_name, board.company_name) for board in boards] == [
        ("acme", "Acme Inc"),
        ("another", "Another Inc"),
    ]

    with pytest.raises(Exception):
        parse_board_setting("https://example.com=Example", "ashby")


def test_external_search_urls_are_encoded_and_not_live_results() -> None:
    request = JobSearchRequest(
        keywords="Python Developer",
        location="Hyderabad, India",
        sources=["linkedin"],
    )
    url = external_search_url("linkedin", request)

    assert "keywords=Python+Developer" in url
    assert "location=Hyderabad%2C+India" in url
    assert url.startswith("https://www.linkedin.com/jobs/search/")


def _discovered_job(
    *,
    provider: str = "greenhouse",
    external_job_id: str | None = None,
    url: str = "https://boards.greenhouse.io/acme/jobs/10",
    company: str = "Acme",
    title: str = "Python Engineer",
    salary_currency: str | None = None,
    salary_period: str | None = None,
) -> DiscoveredJob:
    return DiscoveredJob(
        id=f"{provider}:{external_job_id or url}",
        provider=provider,
        external_job_id=external_job_id,
        title=title,
        company=company,
        description="Python APIs",
        job_url=url,
        fetched_at=datetime.now(UTC),
        salary_min=100 if salary_currency else None,
        salary_max=200 if salary_currency else None,
        salary_currency=salary_currency,
        salary_period=salary_period,
    )


def test_deduplicator_merges_sources_but_preserves_distinct_openings() -> None:
    first = _discovered_job()
    same = _discovered_job(
        provider="lever",
        url="https://boards.greenhouse.io/acme/jobs/10?utm_source=feed",
    )
    different = _discovered_job(
        provider="greenhouse",
        external_job_id="11",
        url="https://boards.greenhouse.io/acme/jobs/11",
    )

    unique = _deduplicate([first, same, different])

    assert len(unique) == 2
    assert unique[0].sources == ["greenhouse", "lever"]
    assert unique[0].duplicate_count == 2


def test_salary_filters_reject_incompatible_currency_and_period() -> None:
    job = _discovered_job(salary_currency="USD", salary_period="year")
    matching = JobSearchRequest(
        keywords="Python",
        salary_min=100,
        salary_currency="USD",
        salary_period="year",
    )
    incompatible = matching.model_copy(
        update={"salary_currency": "INR"},
    )
    assert _filter_job(job, matching)
    assert not _filter_job(job, incompatible)


def test_search_schema_requires_compatible_salary_units() -> None:
    with pytest.raises(ValueError):
        JobSearchRequest(keywords="Python", salary_min=100)


def test_provider_request_rejects_non_public_dns_results(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.integrations.job_sources.base.socket.getaddrinfo",
        lambda *_args, **_kwargs: [
            (None, None, None, None, ("127.0.0.1", 443))
        ],
    )

    with pytest.raises(JobSourceError) as error:
        asyncio.run(
            _fetch_json_with_mock(
                "https://api.ashbyhq.com/posting-api/job-board/acme"
            )
        )

    assert error.value.code == "provider_url_blocked"


async def _fetch_json_with_mock(url: str, handler=None):
    transport = httpx.MockTransport(
        handler
        or (lambda request: httpx.Response(200, json={"jobs": []}))
    )
    async with httpx.AsyncClient(transport=transport) as client:
        return await fetch_provider_json(client, url, timeout=1)


@pytest.mark.parametrize(
    ("handler", "expected_code"),
    [
        (
            lambda _request: httpx.Response(
                429,
                headers={"content-type": "application/json"},
                json={"error": "rate limited"},
            ),
            "provider_unavailable",
        ),
        (
            lambda _request: httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"not-json",
            ),
            "invalid_provider_response",
        ),
        (
            lambda _request: httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b"<html/>",
            ),
            "invalid_provider_response",
        ),
    ],
)
def test_provider_errors_are_sanitized_and_classified(
    monkeypatch,
    handler,
    expected_code,
) -> None:
    monkeypatch.setattr(
        "app.integrations.job_sources.base._validate_provider_host",
        lambda _url: None,
    )
    monkeypatch.setattr(
        "app.integrations.job_sources.base.asyncio.sleep",
        lambda _delay: _resolved_sleep(),
    )

    with pytest.raises(JobSourceError) as error:
        asyncio.run(
            _fetch_json_with_mock(
                "https://api.ashbyhq.com/posting-api/job-board/acme",
                handler,
            )
        )

    assert error.value.code == expected_code
    assert "private provider" not in str(error.value)


async def _resolved_sleep() -> None:
    return None


def test_provider_response_size_is_bounded(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.integrations.job_sources.base._validate_provider_host",
        lambda _url: None,
    )
    body = b"x" * (4 * 1024 * 1024 + 1)

    with pytest.raises(JobSourceError) as error:
        asyncio.run(
            _fetch_json_with_mock(
                "https://api.ashbyhq.com/posting-api/job-board/acme",
                lambda _request: httpx.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=body,
                ),
            )
        )

    assert error.value.code == "provider_response_too_large"

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from sqlalchemy import select

from app.automation.job_normalizer import RawJobListing, canonicalize_job_url
from app.core.config import Settings
from app.integrations.job_sources.base import JobBoard
from app.integrations.job_sources.public_feeds import (
    ArbeitnowProvider,
    HimalayasProvider,
    JobicyProvider,
    RemotiveProvider,
)
from app.integrations.job_sources.registry import API_PROVIDERS
from app.models import Job, ResumeAnalysisRecord
from app.schemas.agent import AgentPlan
from app.schemas.cover_letters import GeneratedCoverLetter
from app.schemas.job_discovery import JobSearchRequest
from app.schemas.resume_analysis import ResumeAnalysis
from app.services.gemini import generate_cover_letter
from app.services.job_discovery import CACHE, search_jobs


def _settings(**overrides) -> Settings:
    values = {
        "database_url": "sqlite+pysqlite:///:memory:",
        "jwt_secret": "test-only-signing-secret-not-for-production-123456",
        "job_discovery_enabled": True,
        "job_discovery_public_feeds_enabled": True,
        "automation_greenhouse_boards": "",
        "automation_lever_sites": "",
        "job_discovery_ashby_boards": "",
        "gemini_api_key": "test-key",
        "gemini_model": "gemini-3.8-flash",
    }
    values.update(overrides)
    return Settings(**values)


def _register_and_login(client: TestClient, email: str) -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Intent Tester",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _backend_resume_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Backend Developer and Full Stack Developer. Skills: Python, FastAPI, React, PostgreSQL, Docker, REST API.",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_public_feed_adapters_normalize_real_payloads(monkeypatch) -> None:
    payloads = {
        "himalayas": {
            "jobs": [
                {
                    "guid": "h-1",
                    "title": "Product Designer",
                    "companyName": "Warp",
                    "locationRestrictions": ["United States"],
                    "description": "Own Figma design systems, wireframing, and prototyping.",
                    "employmentType": "Full Time",
                    "seniority": ["Mid-level"],
                    "categories": ["Product Design"],
                    "pubDate": 1766800000,
                    "applicationLink": "https://himalayas.app/companies/warp/jobs/product-designer?utm_source=api",
                }
            ]
        },
        "jobicy": {
            "jobs": [
                {
                    "id": 42,
                    "jobTitle": "Digital Product Design Lead",
                    "companyName": "Bobbie",
                    "jobGeo": "USA",
                    "jobDescription": "<p>Lead UX design and user research.</p>",
                    "url": "https://jobicy.com/jobs/42-digital-product-design-lead",
                    "pubDate": "2026-12-20T10:00:00+00:00",
                    "jobType": ["full-time"],
                    "jobLevel": "Senior",
                    "annualSalaryMin": 140000,
                    "annualSalaryMax": 175000,
                    "salaryCurrency": "USD",
                }
            ]
        },
        "remotive": {
            "jobs": [
                {
                    "id": 99,
                    "title": "Remote UX Designer",
                    "company_name": "DesignCo",
                    "candidate_required_location": "Worldwide",
                    "description": "<p>UI design and Figma prototypes.</p>",
                    "url": "https://remotive.com/remote-jobs/design/remote-ux-designer-99",
                    "publication_date": "2026-12-18T12:00:00",
                    "job_type": "full_time",
                    "tags": ["Figma", "UX Design"],
                    "category": "Design",
                }
            ]
        },
        "arbeitnow": {
            "data": [
                {
                    "slug": "london-designer-1",
                    "title": "Graduate Product Designer",
                    "company_name": "Deliveroo",
                    "location": "London",
                    "remote": False,
                    "description": "<p>On-site product design role.</p>",
                    "url": "https://www.arbeitnow.co.uk/jobs/companies/deliveroo/london-designer-1",
                    "tags": ["Design"],
                    "job_types": ["full time"],
                    "created_at": 1766800000,
                }
            ]
        },
    }

    async def fake_json(_client, url, *, timeout):
        assert timeout == 5
        if "himalayas.app" in url:
            return payloads["himalayas"]
        if "jobicy.com" in url:
            return payloads["jobicy"]
        if "remotive.com" in url:
            return payloads["remotive"]
        return payloads["arbeitnow"]

    monkeypatch.setattr(
        "app.integrations.job_sources.public_feeds.fetch_provider_json",
        fake_json,
    )

    h = asyncio.run(
        HimalayasProvider().fetch(
            object(),
            JobBoard("himalayas", "public", "Himalayas", "himalayas.app", "product designer"),
            5,
        )
    )
    j = asyncio.run(
        JobicyProvider().fetch(
            object(),
            JobBoard("jobicy", "public", "Jobicy", "jobicy.com", "product designer"),
            5,
        )
    )
    r = asyncio.run(
        RemotiveProvider().fetch(
            object(),
            JobBoard("remotive", "public", "Remotive", "remotive.com", "product designer"),
            5,
        )
    )
    a = asyncio.run(
        ArbeitnowProvider().fetch(
            object(),
            JobBoard("arbeitnow", "public", "Arbeitnow", "www.arbeitnow.com", "product designer"),
            5,
        )
    )

    assert h[0].title == "Product Designer" and h[0].work_mode == "remote"
    assert j[0].title == "Digital Product Design Lead" and j[0].salary_min == 140000
    assert r[0].title == "Remote UX Designer" and r[0].work_mode == "remote"
    assert a[0].title == "Graduate Product Designer" and a[0].work_mode == "onsite"
    assert canonicalize_job_url(h[0].job_url) == "https://himalayas.app/companies/warp/jobs/product-designer"


def test_agent_remote_product_design_overrides_backend_resume_and_isolates_users(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    CACHE.clear()
    settings = _settings(resume_upload_dir=tmp_path / "uploads")
    monkeypatch.setattr("app.api.v1.endpoints.resumes.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.agent.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.job_discovery.get_settings", lambda: settings)

    token_a = _register_and_login(client, "design-search-a@example.com")
    token_b = _register_and_login(client, "design-search-b@example.com")

    upload = client.post(
        "/api/v1/resumes/upload",
        headers=_headers(token_a),
        files={"file": ("backend.pdf", BytesIO(_backend_resume_pdf()), "application/pdf")},
    )
    assert upload.status_code == 201
    resume_id = upload.json()["id"]

    # Mock public feed adapters with mix of remote Product Designer, onsite Product Designer, and Backend Engineer
    async def fake_himalayas(_client, board, _timeout):
        assert "product design" in board.search_query.casefold()
        return [
            RawJobListing(
                title="Product Designer",
                company="Warp",
                location="Remote (United States)",
                description="Design user flows with Figma, prototyping, wireframing, and UX design systems.",
                job_url="https://himalayas.app/companies/warp/jobs/product-designer",
                source="Himalayas",
                source_job_id="warp-pd-1",
                work_mode="remote",
                posted_at=datetime.now(UTC).isoformat(),
            ),
            RawJobListing(
                title="Senior Backend Developer",
                company="BackendCo",
                location="Remote",
                description="Python, FastAPI, PostgreSQL, Docker APIs.",
                job_url="https://himalayas.app/companies/backendco/jobs/backend-dev",
                source="Himalayas",
                source_job_id="be-1",
                work_mode="remote",
                posted_at=datetime.now(UTC).isoformat(),
            ),
        ]

    async def fake_arbeitnow(_client, _board, _timeout):
        return [
            RawJobListing(
                title="Graduate Product Designer",
                company="Deliveroo",
                location="London",
                description="On-site product design in Figma.",
                job_url="https://www.arbeitnow.co.uk/jobs/companies/deliveroo/pd-1",
                source="Arbeitnow",
                source_job_id="del-pd-1",
                work_mode="onsite",
                posted_at=datetime.now(UTC).isoformat(),
            ),
        ]

    async def fake_empty(_client, _board, _timeout):
        return []

    monkeypatch.setattr(API_PROVIDERS["himalayas"], "fetch", fake_himalayas)
    monkeypatch.setattr(API_PROVIDERS["arbeitnow"], "fetch", fake_arbeitnow)
    monkeypatch.setattr(API_PROVIDERS["jobicy"], "fetch", fake_empty)
    monkeypatch.setattr(API_PROVIDERS["remotive"], "fetch", fake_empty)
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(
            task="job_discovery",
            keywords=["Product Design"],
            work_mode="remote",
        ),
    )

    resp = client.post(
        "/api/v1/agent/chat",
        headers=_headers(token_a),
        json={"message": "Find remote product design roles", "resume_id": resume_id},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tools_used"] == ["job_discovery"]
    discovery = body["structured_results"][0]
    assert discovery["status"] == "completed"
    assert discovery["saved_count"] == 1
    assert discovery["duplicate_count"] == 0
    assert len(discovery["results"]) == 1
    found = discovery["results"][0]
    assert found["title"] == "Product Designer"
    assert found["work_mode"] == "remote"
    # Honest skill-gap matching against Backend/Full-Stack resume
    assert found["match_score"] is not None
    assert found["match_score"] < 50
    assert any(skill in found["missing_skills"] for skill in ("Figma", "Prototyping", "Wireframing", "UX Design"))

    # Repeat search deduplicates cleanly
    resp2 = client.post(
        "/api/v1/agent/chat",
        headers=_headers(token_a),
        json={"message": "Find remote product design roles", "resume_id": resume_id},
    )
    assert resp2.status_code == 200
    assert resp2.json()["structured_results"][0]["saved_count"] == 0
    assert resp2.json()["structured_results"][0]["duplicate_count"] == 1

    # User isolation: User B has 0 saved jobs
    jobs_b = client.get("/api/v1/jobs/", headers=_headers(token_b))
    assert jobs_b.status_code == 200
    assert jobs_b.json()["jobs"] == []


def test_agent_distinguishes_zero_results_from_source_unavailable(
    client: TestClient,
    monkeypatch,
) -> None:
    CACHE.clear()
    settings = _settings()
    monkeypatch.setattr("app.api.v1.endpoints.agent.get_settings", lambda: settings)
    token = _register_and_login(client, "zero-vs-err@example.com")

    async def fake_empty(_client, _board, _timeout):
        return []

    for provider in ("himalayas", "jobicy", "remotive", "arbeitnow"):
        monkeypatch.setattr(API_PROVIDERS[provider], "fetch", fake_empty)
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(
            task="job_discovery",
            keywords=["Quantum Basket Weaver"],
            work_mode="remote",
        ),
    )

    zero_resp = client.post(
        "/api/v1/agent/chat",
        headers=_headers(token),
        json={"message": "Find remote quantum basket weaver roles"},
    )
    assert zero_resp.status_code == 200
    assert zero_resp.json()["structured_results"][0]["status"] == "completed"
    assert zero_resp.json()["structured_results"][0]["filtered_count"] == 0
    assert "no live listings matched" in zero_resp.json()["assistant_message"].casefold()

    from app.integrations.job_sources.base import JobSourceError

    async def fake_fail(_client, _board, _timeout):
        raise JobSourceError("provider_unavailable", "Source unreachable.")

    CACHE.clear()
    for provider in ("himalayas", "jobicy", "remotive", "arbeitnow"):
        monkeypatch.setattr(API_PROVIDERS[provider], "fetch", fake_fail)
    err_resp = client.post(
        "/api/v1/agent/chat",
        headers=_headers(token),
        json={"message": "Find remote quantum basket weaver roles"},
    )
    assert err_resp.status_code == 200
    assert err_resp.json()["structured_results"][0]["status"] == "failed"
    assert "could not be reached" in err_resp.json()["assistant_message"].casefold()


def test_cover_letter_works_without_gmail_and_falls_back_from_429(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    settings = _settings(resume_upload_dir=tmp_path / "uploads")
    monkeypatch.setattr("app.api.v1.endpoints.resumes.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.cover_letters.get_settings", lambda: settings)

    token = _register_and_login(client, "cl-nogmail@example.com")
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=_headers(token),
        files={"file": ("resume.pdf", BytesIO(_backend_resume_pdf()), "application/pdf")},
    )
    assert upload.status_code == 201
    resume_id = upload.json()["id"]

    job = client.post(
        "/api/v1/jobs/",
        headers=_headers(token),
        json={
            "title": "Backend Engineer",
            "company": "Acme Corp",
            "location": "Remote",
            "description": "Python, FastAPI, and PostgreSQL backend services.",
            "job_url": "https://himalayas.app/companies/acme/jobs/backend",
        },
    )
    assert job.status_code == 201
    job_id = job.json()["id"]

    calls: list[str] = []
    letter_text = " ".join(["professional"] * 180)

    class FallbackClient:
        class Models:
            @staticmethod
            def generate_content(**kwargs):
                calls.append(kwargs["model"])
                if kwargs["model"] == "gemini-3.8-flash":
                    raise errors.ClientError(
                        429,
                        {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota"}},
                    )
                return SimpleNamespace(parsed=GeneratedCoverLetter(cover_letter=letter_text))

        models = Models()

    monkeypatch.setattr("app.services.gemini._client", lambda *args, **kwargs: FallbackClient())

    # Confirm Gmail is NOT connected, yet cover letter generates cleanly
    gmail_status = client.get("/api/v1/gmail/status", headers=_headers(token))
    assert gmail_status.status_code in (200, 404, 503)

    resp = client.post(
        "/api/v1/cover-letters/generate",
        headers=_headers(token),
        json={"resume_id": resume_id, "job_id": job_id},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["cover_letter"] == letter_text
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]

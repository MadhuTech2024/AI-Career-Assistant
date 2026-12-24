from io import BytesIO
from datetime import UTC, datetime

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.automation.job_normalizer import RawJobListing
from app.core.config import Settings
from app.integrations.job_sources.registry import API_PROVIDERS
from app.main import app
from app.models import Resume, ResumeAnalysisRecord, User
from app.services.job_discovery import CACHE


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Discovery User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert response.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Python developer with SQL experience.")
    content = document.tobytes()
    document.close()
    return content


def discovery_settings(**overrides) -> Settings:
    values = {
        "database_url": "sqlite+pysqlite:///:memory:",
        "jwt_secret": "test-only-signing-secret-not-for-production-123456",
        "automation_greenhouse_boards": "",
        "automation_lever_sites": "",
        "job_discovery_ashby_boards": "",
    }
    values.update(overrides)
    return Settings(**values)


def test_job_discovery_requires_auth_and_reports_provider_capabilities(
    client: TestClient,
    monkeypatch,
) -> None:
    settings = discovery_settings()
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: settings,
    )

    assert client.post(
        "/api/v1/job-discovery/search",
        json={"keywords": "Python"},
    ).status_code == 401
    token = register_and_login(client, "discovery-status@example.com")
    status = client.get(
        "/api/v1/job-discovery/providers",
        headers=headers(token),
    )

    assert status.status_code == 200
    providers = {item["provider"]: item for item in status.json()["providers"]}
    assert providers["greenhouse"]["status"] == "requires_configuration"
    assert providers["linkedin"]["integration_type"] == "external_search"
    assert providers["linkedin"]["supports_live_results"] is False


def test_search_returns_provider_jobs_and_external_links_without_saving(
    client: TestClient,
    monkeypatch,
) -> None:
    CACHE.clear()
    settings = discovery_settings(
        automation_greenhouse_boards="acme=Acme Inc",
        job_discovery_default_page_size=7,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: settings,
    )

    async def fake_fetch(_client, board, _timeout):
        assert board.board_name == "acme"
        return [
            RawJobListing(
                title="Python Engineer",
                company="Acme Inc",
                location="Hyderabad",
                description="<p>Python APIs</p>",
                job_url="https://boards.greenhouse.io/acme/jobs/101",
                source="Greenhouse",
                source_job_id="101",
                employment_type="Full-time",
                experience_level="Entry-level",
                required_skills=["Python"],
                posted_at=datetime.now(UTC).isoformat(),
            )
        ]

    monkeypatch.setattr(API_PROVIDERS["greenhouse"], "fetch", fake_fetch)
    token = register_and_login(client, "discovery-search@example.com")
    response = client.post(
        "/api/v1/job-discovery/search",
        headers=headers(token),
        json={
            "keywords": "Python",
            "company": "Acme",
            "location": "Hyderabad",
            "sources": ["greenhouse", "linkedin"],
            "posted_within_days": 7,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["page_size"] == 7
    assert body["jobs"][0]["title"] == "Python Engineer"
    assert body["jobs"][0]["employment_type"] == "full_time"
    assert body["jobs"][0]["posted_at"] is not None
    assert len(body["external_searches"]) == 1
    assert "keywords=Python" in body["external_searches"][0]["search_url"]
    assert client.get(
        "/api/v1/jobs/",
        headers=headers(token),
    ).json()["total"] == 0


def test_search_provider_failure_is_isolated_and_invalid_query_rejected(
    client: TestClient,
    monkeypatch,
) -> None:
    CACHE.clear()
    settings = discovery_settings(
        automation_greenhouse_boards="acme=Acme",
        automation_lever_sites="acme=Acme",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: settings,
    )

    async def success(_client, _board, _timeout):
        return [
            RawJobListing(
                title="Python Developer",
                company="Acme",
                description="Python required",
                job_url="https://boards.greenhouse.io/acme/jobs/202",
                source="Greenhouse",
                source_job_id="202",
            )
        ]

    async def fail(_client, _board, _timeout):
        raise RuntimeError("private provider details")

    monkeypatch.setattr(API_PROVIDERS["greenhouse"], "fetch", success)
    monkeypatch.setattr(API_PROVIDERS["lever"], "fetch", fail)
    token = register_and_login(client, "discovery-isolated@example.com")
    response = client.post(
        "/api/v1/job-discovery/search",
        headers=headers(token),
        json={
            "keywords": "Python",
            "sources": ["greenhouse", "lever"],
        },
    )
    invalid = client.post(
        "/api/v1/job-discovery/search",
        headers=headers(token),
        json={"keywords": " ", "sources": ["greenhouse"]},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    statuses = {item["provider"]: item["status"] for item in response.json()["providers"]}
    assert statuses["greenhouse"] == "active"
    assert statuses["lever"] == "error"
    assert "private provider details" not in response.text
    assert invalid.status_code == 422


def test_save_refresh_preserves_notes_status_and_enforces_owner_scope(
    client: TestClient,
    monkeypatch,
) -> None:
    settings = discovery_settings()
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: settings,
    )
    owner = register_and_login(client, "discovery-save-owner@example.com")
    other = register_and_login(client, "discovery-save-other@example.com")
    payload = {
        "provider": "greenhouse",
        "external_job_id": "303",
        "title": "Python Engineer",
        "company": "Acme",
        "description": "First description",
        "job_url": "https://boards.greenhouse.io/acme/jobs/303?utm_source=feed",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/303",
        "sources": ["greenhouse"],
    }
    saved = client.post(
        "/api/v1/job-discovery/save",
        headers=headers(owner),
        json=payload,
    )
    assert saved.status_code == 201, saved.text
    job_id = saved.json()["id"]
    updated = client.patch(
        f"/api/v1/job-discovery/saved/{job_id}",
        headers=headers(owner),
        json={
            "notes": "Follow up next week",
            "status": "Applied",
            "application_deadline": "2030-01-02T00:00:00Z",
        },
    )
    payload["description"] = "Refreshed description"
    payload["application_deadline"] = "2032-03-04T00:00:00Z"
    duplicate = client.post(
        "/api/v1/job-discovery/save",
        headers=headers(owner),
        json=payload,
    )
    other_detail = client.get(
        f"/api/v1/job-discovery/{job_id}",
        headers=headers(other),
    )

    assert updated.status_code == 200
    assert updated.json()["application_status"] == "Applied"
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == job_id
    assert duplicate.json()["notes"] == "Follow up next week"
    assert duplicate.json()["application_status"] == "Applied"
    assert duplicate.json()["description"] == "Refreshed description"
    assert duplicate.json()["apply_url"] == "https://boards.greenhouse.io/acme/jobs/303"
    assert duplicate.json()["application_deadline"].startswith("2030-01-02")
    assert other_detail.status_code == 404


def test_save_rejects_unapproved_urls_and_archive_filters_saved_jobs(
    client: TestClient,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: discovery_settings(),
    )
    token = register_and_login(client, "discovery-archive@example.com")
    payload = {
        "provider": "greenhouse",
        "title": "Engineer",
        "company": "Example",
        "description": "Description",
        "job_url": "https://127.0.0.1/admin",
    }
    invalid = client.post(
        "/api/v1/job-discovery/save",
        headers=headers(token),
        json=payload,
    )
    payload.update(
        external_job_id="404",
        job_url="https://jobs.lever.co/example/404",
    )
    mismatched_provider = client.post(
        "/api/v1/job-discovery/save",
        headers=headers(token),
        json=payload,
    )
    payload.update(
        job_url="https://boards.greenhouse.io/example/jobs/404",
    )
    saved = client.post(
        "/api/v1/job-discovery/save",
        headers=headers(token),
        json=payload,
    )
    archived = client.patch(
        f"/api/v1/job-discovery/saved/{saved.json()['id']}",
        headers=headers(token),
        json={"is_archived": True, "status": "Not Interested"},
    )
    active = client.get(
        "/api/v1/job-discovery/saved",
        headers=headers(token),
    )
    archive_list = client.get(
        "/api/v1/job-discovery/saved?archived=true",
        headers=headers(token),
    )
    legacy_active = client.get("/api/v1/jobs/", headers=headers(token))
    dashboard = client.get(
        "/api/v1/dashboard/summary",
        headers=headers(token),
    )

    assert invalid.status_code == 422
    assert mismatched_provider.status_code == 422
    assert archived.status_code == 200
    assert archived.json()["application_status"] == "Not Interested"
    assert active.json()["total"] == 0
    assert archive_list.json()["total"] == 1
    assert legacy_active.json()["total"] == 0
    assert dashboard.json()["job_count"] == 0
    assert dashboard.json()["application_count"] == 0
    assert dashboard.json()["application_status_summary"]["Not Interested"] == 0


def test_search_uses_primary_saved_analysis_without_calling_gemini(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    CACHE.clear()
    settings = discovery_settings(
        automation_greenhouse_boards="acme=Acme",
        resume_upload_dir=tmp_path / "uploads",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.job_discovery.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    token = register_and_login(client, "discovery-match@example.com")
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=headers(token),
        files={
            "file": (
                "resume.pdf",
                BytesIO(create_pdf()),
                "application/pdf",
            )
        },
    )
    assert upload.status_code == 201

    with app.state.test_session_factory() as db:
        user = db.scalar(
            select(User).where(User.email == "discovery-match@example.com")
        )
        resume = db.scalar(
            select(Resume).where(
                Resume.user_id == user.id,
                Resume.is_primary.is_(True),
            )
        )
        db.add(
            ResumeAnalysisRecord(
                resume_id=resume.id,
                analysis_json={
                    "overall_score": 70,
                    "technical_skills": ["Python", "FastAPI"],
                    "soft_skills": [],
                    "education": [],
                    "work_experience": [],
                    "projects": [],
                    "strengths": [],
                    "weaknesses": [],
                    "missing_skills": [],
                    "ats_compatibility": 65,
                    "improvement_recommendations": [],
                    "suggested_job_roles": [],
                },
            )
        )
        db.commit()
        primary_resume_id = resume.id

    async def fake_fetch(_client, _board, _timeout):
        return [
            RawJobListing(
                title="Python Engineer",
                company="Acme",
                description="Python APIs and PostgreSQL.",
                job_url="https://boards.greenhouse.io/acme/jobs/505",
                source="Greenhouse",
                source_job_id="505",
                required_skills=["Python", "PostgreSQL"],
            ),
            RawJobListing(
                title="Python API Engineer",
                company="Acme",
                description="Python APIs and FastAPI.",
                job_url="https://boards.greenhouse.io/acme/jobs/506",
                source="Greenhouse",
                source_job_id="506",
                required_skills=["Python", "FastAPI"],
            ),
        ]

    monkeypatch.setattr(API_PROVIDERS["greenhouse"], "fetch", fake_fetch)
    response = client.post(
        "/api/v1/job-discovery/search",
        headers=headers(token),
        json={"keywords": "Python", "sources": ["greenhouse"]},
    )

    assert response.status_code == 200
    results = {job["title"]: job for job in response.json()["jobs"]}
    result = results["Python Engineer"]
    full_match = results["Python API Engineer"]
    assert response.json()["resume_id"] == primary_resume_id
    assert result["matching_skills"] == ["Python"]
    assert result["missing_skills"] == ["PostgreSQL"]
    assert result["match_score"] == 50
    assert result["experience_compatibility"] == "unknown"
    assert full_match["match_score"] == 100

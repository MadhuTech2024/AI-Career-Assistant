from io import BytesIO

import pymupdf
from fastapi.testclient import TestClient

from app.automation.automation_service import (
    AutomationHistoryStore,
    SourceRequestLimiter,
    discover_jobs,
)
from app.automation.browser_manager import BrowserAutomationError, validate_source_url
from app.automation.job_normalizer import RawJobListing
from app.core.config import Settings
from app.schemas.automation import AutomationSearchRequest


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Automation Test User",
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


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Python developer with SQL experience.")
    content = document.tobytes()
    document.close()
    return content


def settings(**overrides) -> Settings:
    values = {
        "database_url": "sqlite+pysqlite:///:memory:",
        "jwt_secret": "test-only-signing-secret-not-for-production-123456",
        "automation_greenhouse_boards": "",
        "automation_lever_sites": "",
    }
    values.update(overrides)
    return Settings(**values)


def test_automation_api_auth_validation_and_request_scoped_history(
    client: TestClient,
    monkeypatch,
) -> None:
    owner_token = register_and_login(client, "automation-owner@example.com")
    other_token = register_and_login(client, "automation-other@example.com")
    active_settings = settings()
    monkeypatch.setattr(
        "app.api.v1.endpoints.automation.get_settings",
        lambda: active_settings,
    )
    payload = {
        "keywords": ["Python Developer"],
        "location": "Hyderabad",
        "experience_level": "Fresher",
        "skills": ["Python", "SQL"],
        "max_results": 10,
    }

    client.cookies.clear()
    assert client.post("/api/v1/automation/discover", json=payload).status_code == 401
    invalid = client.post(
        "/api/v1/automation/discover",
        headers=auth(owner_token),
        json={"keywords": [], "unknown": "field"},
    )
    assert invalid.status_code == 422

    response = client.post(
        "/api/v1/automation/discover",
        headers=auth(owner_token),
        json=payload,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "source_unconfigured"
    assert body["discovered_count"] == 0
    assert body["saved_count"] == 0
    automation_id = body["automation_id"]

    status_response = client.get(
        f"/api/v1/automation/status/{automation_id}",
        headers=auth(owner_token),
    )
    history = client.get(
        "/api/v1/automation/history",
        headers=auth(owner_token),
    )
    results = client.get(
        f"/api/v1/automation/results/{automation_id}",
        headers=auth(owner_token),
    )
    cross_user = client.get(
        f"/api/v1/automation/results/{automation_id}",
        headers=auth(other_token),
    )

    assert status_response.status_code == 200
    assert "results" not in status_response.json()
    assert history.json()["total"] >= 1
    assert any(
        automation["automation_id"] == automation_id
        for automation in history.json()["automations"]
    )
    assert results.json()["automation_id"] == automation_id
    assert cross_user.status_code == 404
    assert cross_user.json()["error"]["code"] == "automation_not_found"


def test_automation_api_enforces_configured_result_limit(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "automation-limit@example.com")
    monkeypatch.setattr(
        "app.api.v1.endpoints.automation.get_settings",
        lambda: settings(automation_max_results=3),
    )

    response = client.post(
        "/api/v1/automation/discover",
        headers=auth(token),
        json={"keywords": ["Engineer"], "max_results": 4},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "max_results_exceeded"


def test_automation_rejects_resume_owned_by_another_user(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "automation-resume-owner@example.com")
    other_token = register_and_login(client, "automation-resume-other@example.com")
    active_settings = settings(
        automation_greenhouse_boards="acme=Acme Inc",
        resume_upload_dir=tmp_path / "uploads",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.automation.get_settings",
        lambda: active_settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: active_settings,
    )
    uploaded = client.post(
        "/api/v1/resumes/upload",
        headers=auth(other_token),
        files={
            "file": ("resume.pdf", BytesIO(create_pdf()), "application/pdf")
        },
    )
    assert uploaded.status_code == 201

    def should_not_analyze(*_args):
        raise AssertionError("Another user's resume must not reach Gemini.")

    monkeypatch.setattr(
        "app.automation.automation_service.analyze_resume_text",
        should_not_analyze,
    )
    response = client.post(
        "/api/v1/automation/discover",
        headers=auth(owner_token),
        json={
            "keywords": ["Python"],
            "resume_id": uploaded.json()["id"],
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "resume_not_found"


class _FakeManager:
    def __init__(self, _settings) -> None:
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True


def _raw_job(job_id: str = "42", url: str | None = None) -> RawJobListing:
    return RawJobListing(
        title="Python Developer",
        company="Acme Inc",
        location="Hyderabad",
        description="Python and SQL for entry-level engineering.",
        job_url=url or f"https://boards.greenhouse.io/acme/jobs/{job_id}",
        source="Greenhouse",
        source_job_id=job_id,
        experience_level="Fresher",
    )


def test_service_saves_owned_jobs_and_skips_existing_duplicates(client: TestClient) -> None:
    token = register_and_login(client, "automation-save@example.com")
    user_response = client.get("/api/v1/auth/me", headers=auth(token))
    user_id = user_response.json()["id"]
    active_settings = settings(
        automation_greenhouse_boards="acme=Acme Inc",
        automation_source_min_interval_seconds=0,
    )
    criteria = AutomationSearchRequest(
        keywords=["Python"],
        location="Hyderabad",
        experience_level="Fresher",
        skills=["Python"],
    )
    history = AutomationHistoryStore()
    request_limiter = SourceRequestLimiter()

    def fetch_jobs(*_args, **_kwargs):
        return [
            _raw_job(
                "43",
                "https://boards.greenhouse.io/acme/jobs/42?utm_source=other",
            )
        ]

    factory = lambda configured: _FakeManager(configured)
    db = client.app.state.test_session_factory()
    try:
        first = discover_jobs(
            db,
            user_id,
            criteria,
            active_settings,
            manager_factory=factory,
            source_fetcher=fetch_jobs,
            history_store=history,
            request_limiter=request_limiter,
        )
        second = discover_jobs(
            db,
            user_id,
            criteria,
            active_settings,
            manager_factory=factory,
            source_fetcher=fetch_jobs,
            history_store=history,
            request_limiter=request_limiter,
        )
    finally:
        db.close()

    assert first.saved_count == 1
    assert first.results[0].saved_job_id is not None
    assert second.saved_count == 0
    assert second.duplicate_count == 1
    assert second.results[0].duplicate is True
    jobs = client.get("/api/v1/jobs/", headers=auth(token))
    assert jobs.json()["total"] == 1
    assert jobs.json()["jobs"][0]["application_status"] == "Saved"


def test_service_reports_source_failures_without_crashing(client: TestClient) -> None:
    token = register_and_login(client, "automation-failure@example.com")
    user_id = client.get("/api/v1/auth/me", headers=auth(token)).json()["id"]
    active_settings = settings(automation_lever_sites="acme=Acme Inc")
    db = client.app.state.test_session_factory()

    def fail_source(*_args, **_kwargs):
        raise BrowserAutomationError(
            "source_unavailable",
            "The configured public job source could not be reached.",
        )

    try:
        response = discover_jobs(
            db,
            user_id,
            AutomationSearchRequest(keywords=["Python"]),
            active_settings,
            manager_factory=_FakeManager,
            source_fetcher=fail_source,
            history_store=AutomationHistoryStore(),
        )
    finally:
        db.close()

    assert response.status == "failed"
    assert response.sources[0].status == "failed"
    assert response.saved_count == 0


def test_url_policy_rejects_non_https_and_non_allowlisted_targets() -> None:
    for url in (
        "file:///C:/Windows/win.ini",
        "http://boards-api.greenhouse.io/v1/boards/example/jobs",
        "https://127.0.0.1/",
        "https://api.lever.co.evil.example/v0/postings/example",
    ):
        try:
            validate_source_url(url)
        except BrowserAutomationError:
            continue
        raise AssertionError(f"Unsafe URL was not rejected: {url}")


def test_source_request_limiter_enforces_per_board_interval() -> None:
    limiter = SourceRequestLimiter()

    assert limiter.reserve("greenhouse:acme", 60) is True
    assert limiter.reserve("greenhouse:acme", 60) is False
    assert limiter.reserve("lever:acme", 60) is True

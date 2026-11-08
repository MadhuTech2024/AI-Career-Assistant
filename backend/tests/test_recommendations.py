from io import BytesIO
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.schemas.job_match import JobMatchAssessment
from app.services.gemini import GeminiAnalysisError


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Recommendation Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert response.status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def settings_for(tmp_path):
    return SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test",
    )


def create_job(client: TestClient, token: str, title: str) -> dict:
    response = client.post(
        "/api/v1/jobs/",
        headers=auth(token),
        json={
            "title": title,
            "company": f"{title} Labs",
            "location": "Remote",
            "description": f"{title} requires Python, PostgreSQL, and experience.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Python engineer with PostgreSQL experience.")
    content = document.tobytes()
    document.close()
    return content


def create_textless_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page()
    content = document.tobytes()
    document.close()
    return content


def upload_resume(
    client: TestClient,
    token: str,
    monkeypatch,
    tmp_path,
) -> int:
    settings = settings_for(tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    response = client.post(
        "/api/v1/resumes/upload",
        headers=auth(token),
        files={
            "file": (
                "recommendation-resume.pdf",
                BytesIO(create_pdf()),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def assessment(
    matching_skills: list[str],
    missing_skills: list[str],
    experience_relevance: int,
) -> JobMatchAssessment:
    return JobMatchAssessment(
        matching_skills=matching_skills,
        missing_skills=missing_skills,
        experience_relevance=experience_relevance,
        relevant_experience=["Python engineering experience"],
        strengths=["Relevant backend experience"],
        weaknesses=["Experience not stated for every requirement"],
        recommendations=["Document relevant project evidence"],
    )


def request_recommendations(
    client: TestClient,
    token: str,
    resume_id: int | None = None,
    params: str = "",
):
    query = params
    if resume_id is not None:
        query = f"resume_id={resume_id}" + (f"&{params}" if params else "")
    return client.get(
        f"/api/v1/recommendations/{'?' + query if query else ''}",
        headers=auth(token),
    )


def test_recommendations_require_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/recommendations/")
    assert response.status_code == 401


def test_recommendations_use_owned_jobs_match_scores_and_pagination(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-owner@example.com")
    other_token = register_and_login(client, "recommendations-other@example.com")
    upload_resume(client, token, monkeypatch, tmp_path)
    first = create_job(client, token, "Python Engineer")
    second = create_job(client, token, "Backend Engineer")
    create_job(client, other_token, "Private Engineer")

    settings = settings_for(tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings,
    )
    calls = []

    def fake_match(resume_text, description, active_settings):
        calls.append((resume_text, description, active_settings))
        if description.startswith("Python Engineer"):
            return assessment(["Python", "PostgreSQL"], ["AWS"], 80)
        return assessment(["Python"], [], 40)

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        fake_match,
    )

    response = request_recommendations(
        client,
        token,
        params="limit=1",
    )
    assert response.status_code == 200, response.text
    first_page = response.json()
    assert first_page["total_jobs"] == 2
    assert first_page["jobs_evaluated"] == 1
    assert first_page["has_more"] is True
    assert first_page["recommendations"][0]["job_id"] == second["id"]
    assert first_page["recommendations"][0]["match_score"] == 82

    second_page = request_recommendations(
        client,
        token,
        params="limit=1&offset=1",
    )
    assert second_page.status_code == 200
    item = second_page.json()["recommendations"][0]
    assert item["job_id"] == first["id"]
    assert item["match_score"] == 71
    assert item["matching_skills"] == ["Python", "PostgreSQL"]
    assert item["missing_skills"] == ["AWS"]
    assert item["experience_relevance"] == 80
    assert "not detected" in item["learning_suggestions"][0]
    assert item["application_status"] == "Saved"
    assert second_page.json()["has_more"] is False
    assert len(calls) == 2
    assert all("Python engineer with PostgreSQL" in call[0] for call in calls)
    assert all("Private Engineer" not in call[1] for call in calls)


def test_recommendations_can_auto_select_latest_resume_and_return_empty_jobs(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-empty@example.com")
    resume_id = upload_resume(client, token, monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings_for(tmp_path),
    )
    called = False

    def unexpected_match(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Matching must not run when there are no jobs.")

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        unexpected_match,
    )
    response = request_recommendations(client, token)
    assert response.status_code == 200
    assert response.json()["resume_id"] == resume_id
    assert response.json()["total_jobs"] == 0
    assert response.json()["recommendations"] == []
    assert called is False


def test_recommendations_reject_missing_or_other_users_resume(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "recommendations-resume-owner@example.com")
    other_token = register_and_login(client, "recommendations-resume-other@example.com")
    other_resume_id = upload_resume(client, other_token, monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings_for(tmp_path),
    )
    match_called = False

    def unexpected_match(*args, **kwargs):
        nonlocal match_called
        match_called = True
        raise AssertionError("An unowned resume must not be matched.")

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        unexpected_match,
    )
    no_resume = request_recommendations(client, owner_token)
    foreign_resume = request_recommendations(
        client,
        owner_token,
        resume_id=other_resume_id,
    )
    assert no_resume.status_code == 404
    assert no_resume.json()["error"]["code"] == "resume_not_found"
    assert foreign_resume.status_code == 404
    assert foreign_resume.json()["error"]["code"] == "resume_not_found"
    assert match_called is False


def test_recommendations_return_sanitized_gemini_errors(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-provider@example.com")
    resume_id = upload_resume(client, token, monkeypatch, tmp_path)
    create_job(client, token, "Provider Failure Engineer")
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings_for(tmp_path),
    )

    def failing_match(*args, **kwargs):
        raise GeminiAnalysisError(
            502,
            "ai_provider_error",
            "The AI provider could not process the job match.",
        )

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        failing_match,
    )
    response = request_recommendations(client, token, resume_id=resume_id)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ai_provider_error"
    assert "provider" in response.json()["error"]["message"]


def test_textless_resume_is_rejected_without_matching(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-textless@example.com")
    settings = settings_for(tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    upload_response = client.post(
        "/api/v1/resumes/upload",
        headers=auth(token),
        files={
            "file": (
                "textless.pdf",
                BytesIO(create_textless_pdf()),
                "application/pdf",
            )
        },
    )
    assert upload_response.status_code == 201
    resume_id = upload_response.json()["id"]
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings,
    )
    called = False

    def unexpected_match(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("A textless resume must not be sent for matching.")

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        unexpected_match,
    )
    response = request_recommendations(client, token, resume_id=resume_id)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_resume_text"
    assert called is False


def test_recommendations_with_no_detected_skills_use_existing_score(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-no-skills@example.com")
    resume_id = upload_resume(client, token, monkeypatch, tmp_path)
    create_job(client, token, "No Skills Engineer")
    settings = settings_for(tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        lambda *args: assessment([], [], 50),
    )

    response = request_recommendations(client, token, resume_id=resume_id)
    assert response.status_code == 200
    item = response.json()["recommendations"][0]
    assert item["matching_skills"] == []
    assert item["missing_skills"] == []
    assert item["match_score"] == 15
    assert item["learning_suggestions"] == []


def test_recommendations_skip_invalid_job_descriptions_without_matching(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-invalid-job@example.com")
    resume_id = upload_resume(client, token, monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings_for(tmp_path),
    )
    monkeypatch.setattr(
        "app.services.recommendations.list_saved_jobs",
        lambda *args, **kwargs: (
            [(SimpleNamespace(description="  "), "Saved")],
            1,
        ),
    )
    called = False

    def unexpected_match(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Invalid job descriptions must be skipped.")

    monkeypatch.setattr(
        "app.services.recommendations.analyze_job_match",
        unexpected_match,
    )
    response = request_recommendations(
        client,
        token,
        resume_id=resume_id,
    )
    assert response.status_code == 200
    assert response.json()["skipped_jobs"] == 1
    assert response.json()["jobs_evaluated"] == 0
    assert response.json()["recommendations"] == []
    assert called is False


def test_recommendations_preserve_database_error_response(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "recommendations-database@example.com")
    resume_id = upload_resume(client, token, monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.api.v1.endpoints.recommendations.get_settings",
        lambda: settings_for(tmp_path),
    )

    def failing_query(*args, **kwargs):
        raise OperationalError("SELECT jobs", {}, RuntimeError("database down"))

    monkeypatch.setattr(
        "app.services.recommendations.list_saved_jobs",
        failing_query,
    )
    response = request_recommendations(client, token, resume_id=resume_id)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"

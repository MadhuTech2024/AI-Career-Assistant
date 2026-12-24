from io import BytesIO
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.application_status import APPLICATION_STATUSES
from app.main import app
from app.models import ApplicationActivity
from app.schemas.job_match import JobMatchAssessment


def register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Job Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert registration.status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_job(client: TestClient, token: str, **overrides) -> dict:
    payload = {
        "title": "Senior Python Engineer",
        "company": "Example Labs",
        "location": "Remote",
        "description": "Python, PostgreSQL, AWS and team leadership required.",
        "job_url": "https://example.com/jobs/python-engineer",
    }
    payload.update(overrides)
    response = client.post(
        "/api/v1/jobs/",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Python engineer with PostgreSQL experience and project leadership.",
    )
    content = document.tobytes()
    document.close()
    return content


def upload_resume(client: TestClient, token: str) -> int:
    response = client.post(
        "/api/v1/resumes/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "resume.pdf",
                BytesIO(create_pdf()),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_job_crud_is_authenticated_and_user_scoped(client: TestClient) -> None:
    owner_token = register_and_login(client, "jobs-owner@example.com")
    other_token = register_and_login(client, "jobs-other@example.com")
    job = create_job(client, owner_token)
    job_id = job["id"]

    assert job["application_status"] == "Saved"
    client.cookies.clear()
    assert client.get("/api/v1/jobs/").status_code == 401
    assert client.post("/api/v1/jobs/", json={}).status_code == 401

    owner_list = client.get(
        "/api/v1/jobs/",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    other_list = client.get(
        "/api/v1/jobs/",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    owner_detail = client.get(
        f"/api/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    other_detail = client.get(
        f"/api/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    other_delete = client.delete(
        f"/api/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )

    assert owner_list.status_code == 200
    assert owner_list.json()["total"] == 1
    assert owner_list.json()["jobs"][0]["id"] == job_id
    assert other_list.json()["jobs"] == []
    assert owner_detail.status_code == 200
    assert other_detail.status_code == 404
    assert other_delete.status_code == 404

    owner_delete = client.delete(
        f"/api/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert owner_delete.status_code == 200
    application_list = client.get(
        "/api/v1/applications/",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert application_list.json()["total"] == 0
    assert client.get(
        f"/api/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    ).status_code == 404


def test_job_search_filters_and_escapes_user_input(client: TestClient) -> None:
    token = register_and_login(client, "jobs-search@example.com")
    create_job(client, token)
    create_job(
        client,
        token,
        title="Data Engineer",
        company="Other Company",
        location="New York",
        description="Python analytics and data pipelines.",
        job_url="https://example.com/jobs/data",
    )

    response = client.get(
        "/api/v1/jobs/?title=Senior&company=Example&location=Remote&keywords=leadership",
        headers={"Authorization": f"Bearer {token}"},
    )
    search_response = client.get(
        "/api/v1/jobs/?q=python",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["jobs"][0]["title"] == "Senior Python Engineer"
    assert search_response.json()["total"] == 2


def test_deleting_tracker_preserves_the_saved_job_and_can_be_recreated(
    client: TestClient,
) -> None:
    token = register_and_login(client, "tracker-delete@example.com")
    other_token = register_and_login(client, "tracker-delete-other@example.com")
    headers = auth_headers(token)
    job = create_job(client, token)
    tracked = client.get("/api/v1/applications/", headers=headers).json()
    application_id = tracked["applications"][0]["id"]
    denied = client.delete(
        f"/api/v1/applications/{application_id}",
        headers=auth_headers(other_token),
    )
    assert denied.status_code == 404

    deleted = client.delete(
        f"/api/v1/applications/{application_id}",
        headers=headers,
    )

    assert deleted.status_code == 200
    assert "saved job was retained" in deleted.json()["message"]
    assert client.get("/api/v1/applications/", headers=headers).json()["total"] == 0
    with app.state.test_session_factory() as db:
        assert (
            db.scalar(
                select(func.count(ApplicationActivity.id)).where(
                    ApplicationActivity.application_id == application_id
                )
            )
            == 0
        )
    saved = client.get("/api/v1/jobs/", headers=headers).json()
    assert saved["total"] == 1
    assert saved["jobs"][0]["id"] == job["id"]
    assert saved["jobs"][0]["has_application"] is False
    assert saved["jobs"][0]["application_status"] == "Saved"
    discovery_saved = client.get("/api/v1/job-discovery/saved", headers=headers)
    assert discovery_saved.status_code == 200
    assert discovery_saved.json()["jobs"][0]["id"] == job["id"]
    assert discovery_saved.json()["jobs"][0]["has_application"] is False

    updated = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=headers,
        json={"status": "Applied"},
    )
    assert updated.status_code == 200
    assert updated.json()["has_application"] is True
    assert updated.json()["application_status"] == "Applied"
    assert client.get("/api/v1/applications/", headers=headers).json()["total"] == 1


def test_job_validation_rejects_empty_fields_and_non_http_url(
    client: TestClient,
) -> None:
    token = register_and_login(client, "jobs-validation@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    empty_title = client.post(
        "/api/v1/jobs/",
        headers=headers,
        json={
            "title": " ",
            "company": "Example",
            "description": "Description",
        },
    )
    invalid_url = client.post(
        "/api/v1/jobs/",
        headers=headers,
        json={
            "title": "Engineer",
            "company": "Example",
            "description": "Description",
            "job_url": "javascript:alert(1)",
        },
    )

    assert empty_title.status_code == 422
    assert invalid_url.status_code == 422


def test_application_tracker_statuses_and_owner_scope(
    client: TestClient,
) -> None:
    token = register_and_login(client, "applications-list@example.com")
    other_token = register_and_login(client, "applications-other@example.com")
    first = create_job(client, token)
    second = create_job(
        client,
        token,
        title="Backend Engineer",
        company="Other Labs",
        description="Python services.",
        job_url="https://example.com/jobs/backend",
    )

    for status in ("Applied", "Interview", "Rejected", "Offered"):
        update = client.patch(
            f"/api/v1/jobs/{first['id']}/status",
            headers={"Authorization": f"Bearer {token}"},
            json={"status": status},
        )
        assert update.status_code == 200
        assert update.json()["application_status"] == status

    saved = client.patch(
        f"/api/v1/jobs/{second['id']}/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "Saved"},
    )
    listing = client.get(
        "/api/v1/applications/",
        headers={"Authorization": f"Bearer {token}"},
    )
    filtered = client.get(
        "/api/v1/applications/?status=Offered",
        headers={"Authorization": f"Bearer {token}"},
    )
    other_listing = client.get(
        "/api/v1/applications/",
        headers={"Authorization": f"Bearer {other_token}"},
    )

    assert saved.status_code == 200
    assert listing.json()["total"] == 2
    assert filtered.json()["total"] == 1
    assert filtered.json()["applications"][0]["status"] == "Offered"
    assert other_listing.json()["applications"] == []


def test_all_supported_application_statuses_and_invalid_status(
    client: TestClient,
) -> None:
    token = register_and_login(client, "applications-all-statuses@example.com")
    other_token = register_and_login(client, "applications-all-statuses-other@example.com")
    job = create_job(client, token)

    for status in APPLICATION_STATUSES:
        updated = client.patch(
            f"/api/v1/jobs/{job['id']}/status",
            headers=auth_headers(token),
            json={"status": status},
        )
        assert updated.status_code == 200
        assert updated.json()["application_status"] == status

    invalid = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Offer"},
    )
    cross_user_update = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(other_token),
        json={"status": "Rejected"},
    )
    assert invalid.status_code == 422
    assert cross_user_update.status_code == 404


def test_status_update_database_failure_rolls_back_all_changes(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "applications-rollback@example.com")
    job = create_job(client, token)
    application_id = client.get(
        "/api/v1/applications/",
        headers=auth_headers(token),
    ).json()["applications"][0]["id"]

    def fail_commit(_session: Session) -> None:
        raise SQLAlchemyError("injected database failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    failed_update = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Applied"},
    )
    monkeypatch.undo()

    application = client.get(
        "/api/v1/applications/",
        headers=auth_headers(token),
    ).json()["applications"][0]
    history = client.get(
        f"/api/v1/applications/{application_id}/status-history",
        headers=auth_headers(token),
    ).json()["history"]
    activities = client.get(
        f"/api/v1/applications/{application_id}/activity",
        headers=auth_headers(token),
    ).json()["activities"]

    assert failed_update.status_code == 503
    assert application["status"] == "Saved"
    assert application["applied_at"] is None
    assert history == []
    assert [item["event_type"] for item in activities] == ["application_created"]


def test_application_creation_status_history_activity_and_applied_at(
    client: TestClient,
) -> None:
    token = register_and_login(client, "applications-history@example.com")
    other_token = register_and_login(client, "applications-history-other@example.com")
    job = create_job(client, token)
    application_id = client.get(
        "/api/v1/applications/",
        headers=auth_headers(token),
    ).json()["applications"][0]["id"]

    client.cookies.clear()
    assert client.get(
        f"/api/v1/applications/{application_id}/activity"
    ).status_code == 401
    assert client.get(
        f"/api/v1/applications/{application_id}/status-history"
    ).status_code == 401
    initial_activity = client.get(
        f"/api/v1/applications/{application_id}/activity",
        headers=auth_headers(token),
    )
    initial_history = client.get(
        f"/api/v1/applications/{application_id}/status-history",
        headers=auth_headers(token),
    )
    assert initial_activity.status_code == 200
    assert [item["event_type"] for item in initial_activity.json()["activities"]] == [
        "application_created"
    ]
    assert initial_history.json()["history"] == []

    first_applied = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Applied", "notes": "Submitted online"},
    )
    assert first_applied.status_code == 200
    application = client.get(
        "/api/v1/applications/",
        headers=auth_headers(token),
    ).json()["applications"][0]
    first_applied_at = application["applied_at"]
    assert first_applied_at is not None

    assert client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Applied"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/job-discovery/saved/{job['id']}",
        headers=auth_headers(token),
        json={"status": "Technical Interview"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Applied"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=auth_headers(token),
        json={"status": "Offered"},
    ).status_code == 200

    application = client.get(
        "/api/v1/applications/",
        headers=auth_headers(token),
    ).json()["applications"][0]
    history = client.get(
        f"/api/v1/applications/{application_id}/status-history",
        headers=auth_headers(token),
    )
    activities = client.get(
        f"/api/v1/applications/{application_id}/activity",
        headers=auth_headers(token),
    )
    assert application["applied_at"] == first_applied_at
    assert [
        (item["previous_status"], item["new_status"], item["notes"])
        for item in history.json()["history"]
    ] == [
        ("Saved", "Applied", "Submitted online"),
        ("Applied", "Technical Interview", None),
        ("Technical Interview", "Applied", None),
        ("Applied", "Offered", None),
    ]
    assert [item["event_type"] for item in activities.json()["activities"]] == [
        "offer_received",
        "status_changed",
        "status_changed",
        "status_changed",
        "status_changed",
        "application_created",
    ]
    other_activity_access = client.get(
        f"/api/v1/applications/{application_id}/activity",
        headers=auth_headers(other_token),
    )
    other_history_access = client.get(
        f"/api/v1/applications/{application_id}/status-history",
        headers=auth_headers(other_token),
    )
    assert other_activity_access.status_code == 404
    assert other_history_access.status_code == 404
    assert activities.json()["activities"][-1]["event_type"] == "application_created"


def test_direct_applied_creation_and_archived_application_filtering(
    client: TestClient,
) -> None:
    token = register_and_login(client, "applications-archive@example.com")
    job = create_job(client, token, application_status="Applied")
    applications_url = "/api/v1/applications/"
    headers = auth_headers(token)
    application = client.get(applications_url, headers=headers).json()["applications"][0]
    assert application["applied_at"] is not None

    activity_url = f"/api/v1/applications/{application['id']}/activity"
    assert client.get(activity_url, headers=headers).json()["total"] == 1
    archived = client.patch(
        f"/api/v1/job-discovery/saved/{job['id']}",
        headers=headers,
        json={"is_archived": True},
    )
    assert archived.status_code == 200
    assert client.get(applications_url, headers=headers).json()["applications"] == []

    dashboard = client.get("/api/v1/dashboard/summary", headers=headers).json()
    assert dashboard["application_count"] == 0
    assert dashboard["application_status_summary"]["Applied"] == 0
    activities_after_archive = client.get(
        activity_url,
        headers=headers,
    ).json()["activities"]
    assert [item["event_type"] for item in activities_after_archive] == [
        "application_archived",
        "application_created",
    ]
    archived_status_update = client.patch(
        f"/api/v1/jobs/{job['id']}/status",
        headers=headers,
        json={"status": "Screening"},
    )
    assert archived_status_update.status_code == 200
    assert archived_status_update.json()["is_archived"] is True
    assert client.get(applications_url, headers=headers).json()["applications"] == []
    activities_after_status = client.get(
        activity_url,
        headers=headers,
    ).json()["activities"]
    assert [item["event_type"] for item in activities_after_status] == [
        "status_changed",
        "application_archived",
        "application_created",
    ]

    restored = client.patch(
        f"/api/v1/job-discovery/saved/{job['id']}",
        headers=headers,
        json={"is_archived": False},
    )
    assert restored.status_code == 200
    restored_application = client.get(
        applications_url,
        headers=headers,
    ).json()["applications"][0]
    assert restored_application["applied_at"] == application["applied_at"]
    restored_activities = client.get(
        activity_url,
        headers=headers,
    ).json()["activities"]
    assert [item["event_type"] for item in restored_activities] == [
        "application_restored",
        "status_changed",
        "application_archived",
        "application_created",
    ]
    restored_history = client.get(
        f"/api/v1/applications/{application['id']}/status-history",
        headers=headers,
    ).json()["history"]
    assert [
        (item["previous_status"], item["new_status"])
        for item in restored_history
    ] == [("Applied", "Screening")]


def test_match_uses_owned_job_resume_and_transparent_score(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "match-owner@example.com")
    other_token = register_and_login(client, "match-other@example.com")
    job = create_job(client, owner_token)
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_settings",
        lambda: settings,
    )
    resume_id = upload_resume(client, owner_token)
    assessment = JobMatchAssessment(
        matching_skills=["Python", "PostgreSQL"],
        missing_skills=["AWS"],
        experience_relevance=80,
        relevant_experience=["Python engineering experience"],
        strengths=["Strong backend experience"],
        weaknesses=["No cloud deployment experience listed"],
        recommendations=["Add cloud project examples"],
    )
    calls = []

    def fake_match(resume_text, job_description, active_settings):
        calls.append((resume_text, job_description, active_settings))
        return assessment

    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.analyze_job_match",
        fake_match,
    )
    response = client.post(
        f"/api/v1/jobs/{job['id']}/match",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"resume_id": resume_id},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["job_id"] == job["id"]
    assert body["resume_id"] == resume_id
    assert body["matching_skills"] == ["Python", "PostgreSQL"]
    assert body["missing_skills"] == ["AWS"]
    # 70% * (2/3 skill coverage) + 30% * 80 experience = 71.
    assert body["match_score"] == 71
    assert "70%" in body["score_method"]
    assert len(calls) == 1
    assert "Python engineer" in calls[0][0]
    assert "PostgreSQL" in calls[0][1]

    other_job = create_job(client, other_token, title="Private job")
    cross_user_job = client.post(
        f"/api/v1/jobs/{other_job['id']}/match",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"resume_id": resume_id},
    )
    assert cross_user_job.status_code == 404


def test_match_rejects_resume_owned_by_another_user_without_gemini(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "match-private-owner@example.com")
    other_token = register_and_login(client, "match-private-other@example.com")
    job = create_job(client, owner_token)
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_settings",
        lambda: settings,
    )
    resume_id = upload_resume(client, other_token)
    called = False

    def fake_match(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Gemini must not run for another user's resume.")

    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.analyze_job_match",
        fake_match,
    )
    response = client.post(
        f"/api/v1/jobs/{job['id']}/match",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"resume_id": resume_id},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "resume_not_found"
    assert called is False


def test_match_rejects_other_users_job_without_gemini(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "match-job-owner@example.com")
    other_token = register_and_login(client, "match-job-other@example.com")
    job = create_job(client, other_token)
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_settings",
        lambda: settings,
    )
    resume_id = upload_resume(client, owner_token)
    called = False

    def fake_match(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Gemini must not run for another user's job.")

    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.analyze_job_match",
        fake_match,
    )
    response = client.post(
        f"/api/v1/jobs/{job['id']}/match",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"resume_id": resume_id},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "job_not_found"
    assert called is False


def test_match_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/api/v1/jobs/1/match",
        json={"resume_id": 1},
    )

    assert response.status_code == 401

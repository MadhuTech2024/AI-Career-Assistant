from io import BytesIO

import pymupdf
from fastapi.testclient import TestClient


def register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Dashboard Test User",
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


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Dashboard test resume content.")
    content = document.tobytes()
    document.close()
    return content


def upload_resume(client: TestClient, token: str, filename: str) -> dict:
    response = client.post(
        "/api/v1/resumes/upload",
        headers=auth(token),
        files={"file": (filename, BytesIO(create_pdf()), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_job(client: TestClient, token: str, title: str, company: str) -> dict:
    response = client.post(
        "/api/v1/jobs/",
        headers=auth(token),
        json={
            "title": title,
            "company": company,
            "location": "Remote",
            "description": "A dashboard integration test job description.",
            "job_url": "https://example.com/jobs/dashboard-test",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_dashboard_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 401


def test_dashboard_returns_empty_values_for_new_user(
    client: TestClient,
) -> None:
    token = register_and_login(client, "dashboard-empty@example.com")

    response = client.get("/api/v1/dashboard/summary", headers=auth(token))

    assert response.status_code == 200, response.text
    assert response.json() == {
        "resume_count": 0,
        "job_count": 0,
        "application_count": 0,
        "interview_count": 0,
        "offer_count": 0,
        "recent_activities": [],
        "application_status_summary": {
            "Saved": 0,
            "Applied": 0,
            "Screening": 0,
            "Assessment": 0,
            "Interview": 0,
            "Technical Interview": 0,
            "HR Interview": 0,
            "Rejected": 0,
            "Offered": 0,
            "Withdrawn": 0,
            "Not Interested": 0,
        },
        "latest_resume": None,
        "primary_resume": None,
        "recommendations_preview": [],
        "upcoming_interviews": [],
        "overdue_reminders": [],
    }


def test_dashboard_counts_status_distribution_and_latest_resume(
    client: TestClient,
) -> None:
    token = register_and_login(client, "dashboard-counts@example.com")
    first_resume = upload_resume(client, token, "older-resume.pdf")
    latest_resume = upload_resume(client, token, "latest-resume.pdf")
    first_job = create_job(client, token, "Python Engineer", "First Co")
    second_job = create_job(client, token, "Data Engineer", "Second Co")
    third_job = create_job(client, token, "Platform Engineer", "Third Co")

    for job, status in (
        (first_job, "Interview"),
        (second_job, "Offered"),
        (third_job, "HR Interview"),
    ):
        response = client.patch(
            f"/api/v1/jobs/{job['id']}/status",
            headers=auth(token),
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    response = client.get("/api/v1/dashboard/summary", headers=auth(token))

    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["resume_count"] == 2
    assert summary["job_count"] == 3
    assert summary["application_count"] == 3
    assert summary["interview_count"] == 2
    assert summary["offer_count"] == 1
    assert summary["application_status_summary"] == {
        "Saved": 0,
        "Applied": 0,
        "Screening": 0,
        "Assessment": 0,
        "Interview": 1,
        "Technical Interview": 0,
        "HR Interview": 1,
        "Rejected": 0,
        "Offered": 1,
        "Withdrawn": 0,
        "Not Interested": 0,
    }
    assert summary["latest_resume"]["id"] == latest_resume["id"]
    assert summary["latest_resume"]["file_name"] == "latest-resume.pdf"
    assert summary["primary_resume"]["is_primary"] is True
    assert first_resume["id"] != latest_resume["id"]
    assert summary["recommendations_preview"] == []

    activity_descriptions = " ".join(
        f"{activity['title']} {activity['description']}"
        for activity in summary["recent_activities"]
    )
    assert "latest-resume.pdf" in activity_descriptions
    assert "Python Engineer" in activity_descriptions
    assert "Interview" in activity_descriptions


def test_dashboard_only_returns_authenticated_users_data(
    client: TestClient,
) -> None:
    owner_token = register_and_login(client, "dashboard-owner@example.com")
    other_token = register_and_login(client, "dashboard-other@example.com")
    owner_resume = upload_resume(client, owner_token, "owner-private-resume.pdf")
    create_job(client, owner_token, "Owner Private Role", "Owner Private Company")
    upload_resume(client, other_token, "other-private-resume.pdf")
    create_job(client, other_token, "Other Private Role", "Other Private Company")

    owner_response = client.get(
        "/api/v1/dashboard/summary",
        headers=auth(owner_token),
    )
    other_response = client.get(
        "/api/v1/dashboard/summary",
        headers=auth(other_token),
    )

    assert owner_response.status_code == 200
    assert other_response.status_code == 200
    owner_summary = owner_response.json()
    other_summary = other_response.json()
    assert owner_summary["resume_count"] == 1
    assert owner_summary["job_count"] == 1
    assert owner_summary["latest_resume"]["id"] == owner_resume["id"]
    assert "owner-private-resume.pdf" in str(owner_summary["recent_activities"])
    assert "other-private" not in str(owner_summary)
    assert other_summary["resume_count"] == 1
    assert other_summary["job_count"] == 1
    assert "owner-private" not in str(other_summary)


def test_dashboard_previews_are_user_scoped_and_only_show_active_due_records(
    client: TestClient,
) -> None:
    from datetime import UTC, datetime, timedelta

    owner_token = register_and_login(client, "dashboard-preview-owner@example.com")
    other_token = register_and_login(client, "dashboard-preview-other@example.com")
    owner_job = create_job(client, owner_token, "Owner Engineer", "Owner Company")
    other_job = create_job(client, other_token, "Private Engineer", "Private Company")

    def application_for(token: str, job_id: int) -> dict:
        applications = client.get(
            "/api/v1/applications/",
            headers=auth(token),
        ).json()["applications"]
        return next(item for item in applications if item["job_id"] == job_id)

    owner_application = application_for(owner_token, owner_job["id"])
    other_application = application_for(other_token, other_job["id"])
    start = datetime.now(UTC) + timedelta(days=2)
    interview_payload = {
        "title": "Owner interview",
        "interview_type": "technical",
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(hours=1)).isoformat(),
        "timezone": "UTC",
    }

    for token, application, title in (
        (owner_token, owner_application, "Owner interview"),
        (other_token, other_application, "Private interview"),
    ):
        response = client.post(
            "/api/v1/interviews/",
            headers=auth(token),
            json={
                **interview_payload,
                "application_id": application["id"],
                "title": title,
            },
        )
        assert response.status_code == 201, response.text

    for token, application, title in (
        (owner_token, owner_application, "Owner overdue reminder"),
        (other_token, other_application, "Private overdue reminder"),
    ):
        response = client.post(
            "/api/v1/reminders/",
            headers=auth(token),
            json={
                "application_id": application["id"],
                "title": title,
                "reminder_type": "application_follow_up",
                "remind_at": "2020-03-10T09:00:00+00:00",
                "timezone": "UTC",
            },
        )
        assert response.status_code == 201, response.text

    summary = client.get(
        "/api/v1/dashboard/summary",
        headers=auth(owner_token),
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert [item["title"] for item in body["upcoming_interviews"]] == [
        "Owner interview"
    ]
    assert [item["title"] for item in body["overdue_reminders"]] == [
        "Owner overdue reminder"
    ]
    assert "Private" not in str(body)
    assert all(
        item["application_id"] == owner_application["id"]
        for item in body["upcoming_interviews"]
    )


def test_dashboard_returns_only_persisted_analysis_summary(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "dashboard-analysis@example.com")
    resume = upload_resume(client, token, "dashboard-analysis.pdf")

    def fake_analyze(text, settings):
        return {
            "overall_score": 87,
            "technical_skills": ["Python"],
            "soft_skills": [],
            "education": [],
            "work_experience": [],
            "projects": [],
            "strengths": [],
            "weaknesses": [],
            "missing_skills": [],
            "ats_compatibility": 81,
            "improvement_recommendations": [],
            "suggested_job_roles": [],
        }

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fake_analyze,
    )
    analyzed = client.post(
        f"/api/v1/resumes/{resume['id']}/analyze",
        headers=auth(token),
    )
    assert analyzed.status_code == 200

    summary = client.get(
        "/api/v1/dashboard/summary",
        headers=auth(token),
    ).json()

    assert summary["latest_resume"]["id"] == resume["id"]
    assert summary["primary_resume"]["id"] == resume["id"]
    assert summary["primary_resume"]["latest_analysis"]["overall_score"] == 87
    assert summary["primary_resume"]["latest_analysis"]["ats_compatibility"] == 81

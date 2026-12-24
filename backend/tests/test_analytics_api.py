from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Application


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Analytics Test User",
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


def create_application(
    client: TestClient,
    token: str,
    suffix: str,
    status: str | None = None,
) -> dict:
    payload = {
        "title": f"Engineer {suffix}",
        "company": f"Company {suffix}",
        "description": "Analytics test job.",
        "job_url": f"https://example.com/jobs/{suffix}",
    }
    if status is not None:
        payload["application_status"] = status
    response = client.post("/api/v1/jobs/", headers=auth(token), json=payload)
    assert response.status_code == 201, response.text
    return next(
        item
        for item in client.get(
            "/api/v1/applications/",
            headers=auth(token),
        ).json()["applications"]
        if item["job_id"] == response.json()["id"]
    )


def change_status(
    client: TestClient,
    token: str,
    job_id: int,
    status: str,
) -> None:
    response = client.patch(
        f"/api/v1/jobs/{job_id}/status",
        headers=auth(token),
        json={"status": status},
    )
    assert response.status_code == 200, response.text


def make_interview(application_id: int, title: str, kind: str) -> dict:
    start = datetime(2035, 3, 10, 9, tzinfo=ZoneInfo("America/New_York"))
    return {
        "application_id": application_id,
        "title": title,
        "interview_type": kind,
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(hours=1)).isoformat(),
        "timezone": "America/New_York",
    }


def make_reminder(
    application_id: int | None,
    title: str,
    reminder_type: str,
    remind_at: str,
) -> dict:
    payload = {
        "title": title,
        "reminder_type": reminder_type,
        "remind_at": remind_at,
        "timezone": "UTC",
    }
    if application_id is not None:
        payload["application_id"] = application_id
    return payload


def test_analytics_counts_conversions_archives_and_user_scope(
    client: TestClient,
) -> None:
    owner = register_and_login(client, "analytics-owner@example.com")
    other = register_and_login(client, "analytics-other@example.com")
    technical = create_application(client, owner, "technical")
    rejected = create_application(client, owner, "rejected")
    offered = create_application(client, owner, "offered")
    withdrawn = create_application(client, owner, "withdrawn")
    archived = create_application(client, owner, "archived")
    saved = create_application(client, owner, "saved")
    other_application = create_application(client, other, "other")
    for application, final_status in (
        (technical, "Technical Interview"),
        (rejected, "Rejected"),
        (offered, "Offered"),
        (withdrawn, "Withdrawn"),
        (archived, "Applied"),
    ):
        change_status(
            client,
            owner,
            application["job_id"],
            "Applied",
        )
        if final_status != "Applied":
            change_status(
                client,
                owner,
                application["job_id"],
                final_status,
            )
    change_status(client, other, other_application["job_id"], "Applied")
    assert client.patch(
        f"/api/v1/job-discovery/saved/{archived['job_id']}",
        headers=auth(owner),
        json={"is_archived": True},
    ).status_code == 200

    scheduled = client.post(
        "/api/v1/interviews/",
        headers=auth(owner),
        json=make_interview(technical["id"], "Technical round", "technical"),
    )
    completed = client.post(
        "/api/v1/interviews/",
        headers=auth(owner),
        json=make_interview(technical["id"], "Completed round", "screening"),
    )
    cancelled = client.post(
        "/api/v1/interviews/",
        headers=auth(owner),
        json=make_interview(technical["id"], "Cancelled round", "hr"),
    )
    offered_interview = client.post(
        "/api/v1/interviews/",
        headers=auth(owner),
        json=make_interview(offered["id"], "Offer-stage round", "final"),
    )
    assert all(
        response.status_code == 201
        for response in (scheduled, completed, cancelled, offered_interview)
    )
    assert client.post(
        f"/api/v1/interviews/{completed.json()['id']}/complete",
        headers=auth(owner),
    ).status_code == 200
    assert client.post(
        f"/api/v1/interviews/{cancelled.json()['id']}/cancel",
        headers=auth(owner),
    ).status_code == 200

    for payload in (
        make_reminder(
            technical["id"],
            "Recruiter follow-up",
            "recruiter_follow_up",
            "2020-01-01T09:00:00+00:00",
        ),
        make_reminder(
            None,
            "General overdue",
            "custom",
            "2020-01-01T09:00:00+00:00",
        ),
        make_reminder(
            archived["id"],
            "Archived follow-up",
            "application_follow_up",
            "2020-01-01T09:00:00+00:00",
        ),
    ):
        response = client.post(
            "/api/v1/reminders/",
            headers=auth(owner),
            json=payload,
        )
        assert response.status_code == 201, response.text

    response = client.get(
        "/api/v1/analytics/summary?period=12m&timezone=Asia%2FKolkata",
        headers=auth(owner),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    applications = body["applications"]
    assert applications["timezone"] == "Asia/Kolkata"
    assert applications["total_active_applications"] == 1
    assert applications["total_saved_jobs"] == 1
    assert applications["total_applied"] == 4
    assert applications["interview_stage_count"] == 1
    assert applications["offer_count"] == 1
    assert applications["rejected_count"] == 1
    assert applications["withdrawn_count"] == 1
    assert applications["archived_count"] == 1
    assert applications["submitted_active_count"] == 3
    assert applications["applications_created_in_period"] == 5
    assert applications["applications_submitted_in_period"] == 4
    assert applications["conversions"]["saved_to_applied"] == {
        "numerator": 4,
        "denominator": 5,
        "rate_percent": 80.0,
    }
    assert applications["conversions"]["applied_to_interview"] == {
        "numerator": 2,
        "denominator": 3,
        "rate_percent": 66.67,
    }
    assert applications["conversions"]["interview_to_offer"] == {
        "numerator": 1,
        "denominator": 2,
        "rate_percent": 50.0,
    }
    assert applications["conversions"]["application_to_offer"]["rate_percent"] == (
        33.33
    )
    assert applications["conversions"]["rejection_rate"]["rate_percent"] == 33.33

    interviews = body["interviews"]
    assert interviews["total_interviews"] == 4
    assert interviews["upcoming_interviews"] == 2
    assert interviews["completed_interviews"] == 1
    assert interviews["cancelled_interviews"] == 1
    assert interviews["by_type"] == {
        "technical": 1,
        "screening": 1,
        "hr": 1,
        "final": 1,
    }
    assert interviews["interview_to_offer"]["rate_percent"] == 50.0
    assert body["reminders"] == {
        "pending_followups": 1,
        "overdue_reminders": 2,
    }

    other_body = client.get(
        "/api/v1/analytics/applications",
        headers=auth(other),
    ).json()
    assert other_body["total_applied"] == 1
    assert other_body["total_active_applications"] == 1


def test_analytics_empty_account_zero_denominators_and_validation(
    client: TestClient,
) -> None:
    token = register_and_login(client, "analytics-empty@example.com")
    client.cookies.clear()
    assert client.get("/api/v1/analytics/summary").status_code == 401
    response = client.get("/api/v1/analytics/summary", headers=auth(token))
    assert response.status_code == 200, response.text
    apps = response.json()["applications"]
    assert apps["total_active_applications"] == 0
    assert apps["total_saved_jobs"] == 0
    assert apps["total_applied"] == 0
    assert apps["conversions"]["saved_to_applied"]["rate_percent"] == 0
    assert apps["conversions"]["applied_to_interview"]["rate_percent"] == 0
    assert apps["conversions"]["application_to_offer"]["rate_percent"] == 0
    assert response.json()["interviews"]["total_interviews"] == 0
    assert response.json()["reminders"]["overdue_reminders"] == 0
    assert response.json()["trends"]["monthly"]
    assert client.get(
        "/api/v1/analytics/applications?period=invalid",
        headers=auth(token),
    ).status_code == 422
    assert client.get(
        "/api/v1/analytics/applications?timezone=Mars%2FOlympus",
        headers=auth(token),
    ).status_code == 422
    for period, expected_months in (("6m", 6), ("12m", 12)):
        trends = client.get(
            f"/api/v1/analytics/applications/trends?period={period}",
            headers=auth(token),
        )
        assert trends.status_code == 200
        assert len(trends.json()["monthly"]) == expected_months


def test_monthly_submissions_use_reporting_timezone_boundaries(
    client: TestClient,
    monkeypatch,
) -> None:
    import app.services.analytics as analytics_service

    owner = register_and_login(client, "analytics-months@example.com")
    december = create_application(client, owner, "december")
    january = create_application(client, owner, "january")
    fixed_now = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz else fixed_now.replace(tzinfo=None)

    monkeypatch.setattr(analytics_service, "datetime", FrozenDateTime)
    session_factory = app.state.test_session_factory
    with session_factory() as db:
        december_row = db.scalar(
            select(Application).where(Application.id == december["id"])
        )
        january_row = db.scalar(
            select(Application).where(Application.id == january["id"])
        )
        assert december_row is not None and january_row is not None
        december_row.applied_at = datetime(2025, 12, 31, 18, 0, tzinfo=UTC)
        january_row.applied_at = datetime(2025, 12, 31, 20, 0, tzinfo=UTC)
        db.commit()

    trends = client.get(
        "/api/v1/analytics/applications/trends?period=30d&timezone=Asia%2FKolkata",
        headers=auth(owner),
    )
    assert trends.status_code == 200, trends.text
    monthly = {item["month"]: item for item in trends.json()["monthly"]}
    assert set(monthly) == {"2025-12", "2026-01"}
    assert monthly["2025-12"]["applications_submitted"] == 1
    assert monthly["2026-01"]["applications_submitted"] == 1
    assert sum(item["applications_created"] for item in monthly.values()) == 0

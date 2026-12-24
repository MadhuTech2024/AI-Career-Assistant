from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Timeline Test User",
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


def create_application(client: TestClient, token: str, suffix: str) -> dict:
    response = client.post(
        "/api/v1/jobs/",
        headers=auth(token),
        json={
            "title": f"Engineer {suffix}",
            "company": f"Company {suffix}",
            "description": "Timeline test job.",
            "job_url": f"https://example.com/jobs/{suffix}",
        },
    )
    assert response.status_code == 201, response.text
    return next(
        item
        for item in client.get(
            "/api/v1/applications/",
            headers=auth(token),
        ).json()["applications"]
        if item["job_id"] == response.json()["id"]
    )


def interview_payload(application_id: int) -> dict:
    start = datetime(2030, 3, 10, 9, tzinfo=ZoneInfo("America/New_York"))
    return {
        "application_id": application_id,
        "title": "Screening call",
        "interview_type": "screening",
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(hours=1)).isoformat(),
        "timezone": "America/New_York",
    }


def reminder_payload(application_id: int, **overrides) -> dict:
    payload = {
        "application_id": application_id,
        "title": "Recruiter follow-up",
        "reminder_type": "recruiter_follow_up",
        "remind_at": "2030-03-10T09:00:00-04:00",
        "timezone": "America/New_York",
    }
    payload.update(overrides)
    return payload


def test_activity_timeline_paginates_filters_and_resolves_related_items(
    client: TestClient,
) -> None:
    token = register_and_login(client, "timeline-paging@example.com")
    application = create_application(client, token, "paging")
    application_id = application["id"]
    job_id = application["job_id"]
    client.patch(
        f"/api/v1/jobs/{job_id}/status",
        headers=auth(token),
        json={"status": "Applied"},
    )
    scheduled = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=interview_payload(application_id),
    )
    assert scheduled.status_code == 201, scheduled.text
    reminder = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(application_id),
    )
    assert reminder.status_code == 201, reminder.text

    url = f"/api/v1/applications/{application_id}/activity"
    first_page = client.get(
        f"{url}?limit=2&offset=0",
        headers=auth(token),
    )
    assert first_page.status_code == 200, first_page.text
    body = first_page.json()
    assert body["total"] == 4
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert body["activities"][0]["id"] > body["activities"][1]["id"]
    assert body["activities"][0]["related_application"] == {
        "id": application_id,
        "job_id": job_id,
        "job_title": "Engineer paging",
        "company": "Company paging",
        "status": "Applied",
        "is_archived": False,
    }
    remaining = client.get(
        f"{url}?limit=2&offset=2",
        headers=auth(token),
    ).json()
    assert remaining["total"] == 4
    assert len(remaining["activities"]) == 2

    interview_event = client.get(
        f"{url}?event_type=interview_scheduled",
        headers=auth(token),
    ).json()
    assert interview_event["total"] == 1
    assert interview_event["activities"][0]["title"] == "Interview scheduled"
    assert interview_event["activities"][0]["related_interview_id"] == (
        scheduled.json()["id"]
    )
    reminder_event = client.get(
        f"{url}?event_type=reminder_created",
        headers=auth(token),
    ).json()
    assert reminder_event["activities"][0]["related_reminder_id"] == (
        reminder.json()["id"]
    )
    assert client.get(
        f"{url}?event_type=not_a_real_event",
        headers=auth(token),
    ).status_code == 422
    assert client.get(
        f"{url}?limit=101",
        headers=auth(token),
    ).status_code == 422


def test_timeline_date_ranges_are_timezone_aware_and_read_only(
    client: TestClient,
) -> None:
    token = register_and_login(client, "timeline-dates@example.com")
    application = create_application(client, token, "dates")
    url = f"/api/v1/applications/{application['id']}/activity"
    before = client.get(url, headers=auth(token)).json()
    assert before["total"] == 1
    assert datetime.fromisoformat(
        before["activities"][0]["timestamp"]
    ).utcoffset() == timedelta(0)

    after_future = datetime.now(UTC) + timedelta(days=1)
    no_rows = client.get(
        url,
        params={"since": after_future.isoformat()},
        headers=auth(token),
    )
    assert no_rows.status_code == 200
    assert no_rows.json()["total"] == 0

    assert client.get(
        url,
        params={"since": "2030-01-01T00:00:00"},
        headers=auth(token),
    ).status_code == 422
    assert client.get(
        url,
        params={
            "since": "2031-01-01T00:00:00Z",
            "until": "2030-01-01T00:00:00Z",
        },
        headers=auth(token),
    ).status_code == 422

    after = client.get(url, headers=auth(token)).json()
    assert after["total"] == before["total"]
    assert after["activities"][0]["id"] == before["activities"][0]["id"]


def test_timeline_contains_status_notes_archive_interview_and_reminder_events(
    client: TestClient,
) -> None:
    token = register_and_login(client, "timeline-events@example.com")
    application = create_application(client, token, "events")
    application_id = application["id"]
    job_id = application["job_id"]
    client.patch(
        f"/api/v1/jobs/{job_id}/status",
        headers=auth(token),
        json={"status": "Offered"},
    )
    client.patch(
        f"/api/v1/job-discovery/saved/{job_id}",
        headers=auth(token),
        json={"notes": "Recruiter shared next steps."},
    )
    created_interview = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=interview_payload(application_id),
    )
    assert created_interview.status_code == 201
    interview_id = created_interview.json()["id"]
    assert client.post(
        f"/api/v1/interviews/{interview_id}/complete",
        headers=auth(token),
    ).status_code == 200

    created_reminder = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(application_id),
    )
    assert created_reminder.status_code == 201
    reminder_id = created_reminder.json()["id"]
    assert client.post(
        f"/api/v1/reminders/{reminder_id}/complete",
        headers=auth(token),
    ).status_code == 200

    assert client.patch(
        f"/api/v1/job-discovery/saved/{job_id}",
        headers=auth(token),
        json={"is_archived": True},
    ).status_code == 200
    archived_timeline = client.get(
        f"/api/v1/applications/{application_id}/activity",
        headers=auth(token),
    ).json()
    assert archived_timeline["activities"][0]["event_type"] == "application_archived"
    assert archived_timeline["activities"][0]["related_application"]["is_archived"]

    assert client.patch(
        f"/api/v1/job-discovery/saved/{job_id}",
        headers=auth(token),
        json={"is_archived": False},
    ).status_code == 200
    event_types = {
        item["event_type"]
        for item in client.get(
            f"/api/v1/applications/{application_id}/activity",
            headers=auth(token),
        ).json()["activities"]
    }
    assert {
        "application_created",
        "status_changed",
        "offer_received",
        "note_added",
        "interview_scheduled",
        "interview_completed",
        "reminder_created",
        "reminder_completed",
        "application_archived",
        "application_restored",
    } <= event_types


def test_timeline_authentication_ownership_and_archived_history(
    client: TestClient,
) -> None:
    owner = register_and_login(client, "timeline-owner@example.com")
    other = register_and_login(client, "timeline-other@example.com")
    application = create_application(client, owner, "private")
    url = f"/api/v1/applications/{application['id']}/activity"
    client.cookies.clear()
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth(other)).status_code == 404
    assert client.get(
        "/api/v1/applications/999999/activity",
        headers=auth(owner),
    ).status_code == 404

    assert client.patch(
        f"/api/v1/job-discovery/saved/{application['job_id']}",
        headers=auth(owner),
        json={"is_archived": True},
    ).status_code == 200
    timeline = client.get(url, headers=auth(owner))
    assert timeline.status_code == 200
    assert timeline.json()["total"] == 2

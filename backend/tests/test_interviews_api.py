from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Interview Test User",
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
            "location": "Remote",
            "description": "Interview API test job.",
            "job_url": f"https://example.com/jobs/{suffix}",
        },
    )
    assert response.status_code == 201, response.text
    applications = client.get("/api/v1/applications/", headers=auth(token))
    return next(
        item
        for item in applications.json()["applications"]
        if item["job_id"] == response.json()["id"]
    )


def schedule_payload(application_id: int, **overrides) -> dict:
    start = datetime(2030, 3, 10, 9, 0, tzinfo=ZoneInfo("America/New_York"))
    end = start + timedelta(hours=1)
    payload = {
        "application_id": application_id,
        "title": "Technical interview",
        "interview_type": "technical",
        "scheduled_start": start.isoformat(),
        "scheduled_end": end.isoformat(),
        "timezone": "America/New_York",
        "interviewer_name": "Alex Recruiter",
        "interviewer_email": "alex@example.com",
        "meeting_url": "https://meet.example.com/room",
        "location": "Video call",
        "preparation_notes": "Review project architecture.",
    }
    payload.update(overrides)
    return payload


def test_interview_creation_validation_and_activity(client: TestClient) -> None:
    token = register_and_login(client, "interview-create@example.com")
    application = create_application(client, token, "create")

    client.cookies.clear()
    assert client.post(
        "/api/v1/interviews/",
        json=schedule_payload(application["id"]),
    ).status_code == 401

    response = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"]),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["application_id"] == application["id"]
    assert body["application"]["company"] == "Company create"
    assert body["application"]["job_title"] == "Engineer create"
    assert body["status"] == "scheduled"
    assert body["timezone"] == "America/New_York"
    assert datetime.fromisoformat(body["scheduled_start"]) == datetime(
        2030,
        3,
        10,
        13,
        tzinfo=UTC,
    )
    assert "user_id" not in body

    activities = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    scheduled = [item for item in activities if item["event_type"] == "interview_scheduled"]
    assert len(scheduled) == 1
    assert scheduled[0]["event_metadata"]["interview_id"] == body["id"]
    assert scheduled[0]["event_metadata"]["new_schedule"]["timezone"] == (
        "America/New_York"
    )
    duplicate = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"]),
    )
    assert duplicate.status_code == 409
    refreshed_activities = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    assert [
        item["event_type"]
        for item in refreshed_activities
        if item["event_type"] == "interview_scheduled"
    ] == ["interview_scheduled"]

    invalid_payloads = [
        schedule_payload(application["id"], interview_type="phone"),
        schedule_payload(application["id"], interviewer_email="not-an-email"),
        schedule_payload(application["id"], meeting_url="javascript:alert(1)"),
        schedule_payload(application["id"], timezone="Mars/Olympus"),
        schedule_payload(
            application["id"],
            scheduled_start="2030-03-10T09:00:00+00:00",
        ),
        schedule_payload(application["id"], user_id=999),
        schedule_payload(
            application["id"],
            scheduled_start="2030-03-10T09:00:00",
        ),
        schedule_payload(
            application["id"],
            scheduled_end="2030-03-10T08:00:00-04:00",
        ),
        schedule_payload(application["id"], title=" "),
    ]
    for payload in invalid_payloads:
        invalid = client.post(
            "/api/v1/interviews/",
            headers=auth(token),
            json=payload,
        )
        assert invalid.status_code == 422, invalid.text


def test_application_ownership_and_interview_endpoint_scope(
    client: TestClient,
) -> None:
    owner = register_and_login(client, "interview-owner@example.com")
    other = register_and_login(client, "interview-other@example.com")
    application = create_application(client, owner, "private")
    cross_application = client.post(
        "/api/v1/interviews/",
        headers=auth(other),
        json=schedule_payload(application["id"]),
    )
    assert cross_application.status_code == 404

    created = client.post(
        "/api/v1/interviews/",
        headers=auth(owner),
        json=schedule_payload(application["id"]),
    )
    interview_id = created.json()["id"]
    assert client.get(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(other),
    ).status_code == 404
    assert client.patch(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(other),
        json={"title": "Hijacked"},
    ).status_code == 404
    assert client.post(
        f"/api/v1/interviews/{interview_id}/complete",
        headers=auth(other),
    ).status_code == 404
    assert client.post(
        f"/api/v1/interviews/{interview_id}/cancel",
        headers=auth(other),
    ).status_code == 404
    assert client.post(
        f"/api/v1/interviews/{interview_id}/reschedule",
        headers=auth(other),
        json={
            "scheduled_start": "2030-03-12T09:00:00-04:00",
            "scheduled_end": "2030-03-12T10:00:00-04:00",
            "timezone": "America/New_York",
        },
    ).status_code == 404
    assert client.get(
        f"/api/v1/applications/{application['id']}/interviews/",
        headers=auth(other),
    ).status_code == 404

    own_interviews = client.get("/api/v1/interviews/", headers=auth(other))
    assert own_interviews.status_code == 200
    assert own_interviews.json()["interviews"] == []


def test_interview_list_filters_sorting_pagination_and_application_route(
    client: TestClient,
) -> None:
    token = register_and_login(client, "interview-list@example.com")
    first_app = create_application(client, token, "list-first")
    second_app = create_application(client, token, "list-second")
    first_start = datetime(2030, 3, 10, 9, tzinfo=UTC)
    second_start = first_start + timedelta(days=2)
    requests = [
        schedule_payload(
            first_app["id"],
            title="Technical round",
            scheduled_start=first_start.isoformat(),
            scheduled_end=(first_start + timedelta(hours=1)).isoformat(),
            timezone="UTC",
            interview_type="technical",
        ),
        schedule_payload(
            second_app["id"],
            title="HR round",
            scheduled_start=second_start.isoformat(),
            scheduled_end=(second_start + timedelta(hours=1)).isoformat(),
            timezone="UTC",
            interview_type="hr",
        ),
    ]
    created = [
        client.post("/api/v1/interviews/", headers=auth(token), json=payload)
        for payload in requests
    ]
    assert all(response.status_code == 201 for response in created)

    first_page = client.get(
        "/api/v1/interviews/?sort=asc&limit=1&offset=0",
        headers=auth(token),
    ).json()
    second_page = client.get(
        "/api/v1/interviews/?sort=desc&limit=1&offset=0",
        headers=auth(token),
    ).json()
    filtered = client.get(
        "/api/v1/interviews/?interview_type=hr",
        headers=auth(token),
    ).json()
    app_interviews = client.get(
        f"/api/v1/applications/{first_app['id']}/interviews/",
        headers=auth(token),
    ).json()

    assert first_page["total"] == 2
    assert first_page["interviews"][0]["id"] == created[0].json()["id"]
    assert second_page["interviews"][0]["id"] == created[1].json()["id"]
    assert filtered["total"] == 1
    assert filtered["interviews"][0]["interview_type"] == "hr"
    assert app_interviews["total"] == 1
    assert app_interviews["interviews"][0]["application_id"] == first_app["id"]


def test_interview_patch_is_partial_and_does_not_change_schedule(
    client: TestClient,
) -> None:
    token = register_and_login(client, "interview-patch@example.com")
    application = create_application(client, token, "patch")
    created = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"]),
    )
    interview_id = created.json()["id"]

    updated = client.patch(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(token),
        json={"title": "Updated title", "location": None},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["title"] == "Updated title"
    assert body["location"] is None
    assert body["interviewer_name"] == "Alex Recruiter"
    assert body["preparation_notes"] == "Review project architecture."
    assert body["scheduled_start"] == created.json()["scheduled_start"]
    assert body["status"] == "scheduled"
    assert client.patch(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(token),
        json={"application_id": 999},
    ).status_code == 422
    assert client.patch(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(token),
        json={},
    ).status_code == 422


def test_reschedule_records_schedules_and_is_idempotent(
    client: TestClient,
) -> None:
    token = register_and_login(client, "interview-reschedule@example.com")
    application = create_application(client, token, "reschedule")
    created = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"]),
    )
    interview_id = created.json()["id"]
    original_start = created.json()["scheduled_start"]
    new_start = datetime(
        2030,
        3,
        12,
        11,
        30,
        tzinfo=ZoneInfo("Asia/Kolkata"),
    )
    payload = {
        "scheduled_start": new_start.isoformat(),
        "scheduled_end": (new_start + timedelta(minutes=45)).isoformat(),
        "timezone": "Asia/Kolkata",
    }
    rescheduled = client.post(
        f"/api/v1/interviews/{interview_id}/reschedule",
        headers=auth(token),
        json=payload,
    )
    repeated = client.post(
        f"/api/v1/interviews/{interview_id}/reschedule",
        headers=auth(token),
        json=payload,
    )
    assert rescheduled.status_code == 200
    assert rescheduled.json()["status"] == "rescheduled"
    assert rescheduled.json()["timezone"] == "Asia/Kolkata"
    assert repeated.json()["scheduled_start"] == rescheduled.json()["scheduled_start"]

    activities = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    events = [item for item in activities if item["event_type"] == "interview_rescheduled"]
    assert len(events) == 1
    metadata = events[0]["event_metadata"]
    assert metadata["interview_id"] == interview_id
    assert datetime.fromisoformat(
        metadata["previous_schedule"]["scheduled_start"]
    ).astimezone(UTC) == datetime.fromisoformat(original_start).astimezone(UTC)
    assert metadata["new_schedule"]["timezone"] == "Asia/Kolkata"

    upcoming = client.get(
        "/api/v1/interviews/?status=rescheduled",
        headers=auth(token),
    ).json()
    assert upcoming["total"] == 1
    assert upcoming["interviews"][0]["status"] == "rescheduled"


def test_complete_cancel_duplicate_operations_and_preserve_schedule(
    client: TestClient,
) -> None:
    token = register_and_login(client, "interview-close@example.com")
    application = create_application(client, token, "close")
    first = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"], title="Complete me"),
    ).json()
    second = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(
            application["id"],
            title="Cancel me",
            scheduled_start="2030-03-12T09:00:00-04:00",
            scheduled_end="2030-03-12T10:00:00-04:00",
        ),
    ).json()

    completed = client.post(
        f"/api/v1/interviews/{first['id']}/complete",
        headers=auth(token),
    )
    completed_again = client.post(
        f"/api/v1/interviews/{first['id']}/complete",
        headers=auth(token),
    )
    cancelled = client.post(
        f"/api/v1/interviews/{second['id']}/cancel",
        headers=auth(token),
    )
    cancelled_again = client.post(
        f"/api/v1/interviews/{second['id']}/cancel",
        headers=auth(token),
    )

    assert completed.status_code == completed_again.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["scheduled_start"] == first["scheduled_start"]
    assert cancelled.status_code == cancelled_again.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["scheduled_start"] == second["scheduled_start"]
    assert client.post(
        f"/api/v1/interviews/{first['id']}/cancel",
        headers=auth(token),
    ).status_code == 409
    assert client.post(
        f"/api/v1/interviews/{second['id']}/complete",
        headers=auth(token),
    ).status_code == 409

    events = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    event_types = [item["event_type"] for item in events]
    assert event_types.count("interview_completed") == 1
    assert event_types.count("interview_cancelled") == 1


def test_timezone_round_trip_for_daylight_saving_offsets(
    client: TestClient,
) -> None:
    token = register_and_login(client, "interview-timezone@example.com")
    application = create_application(client, token, "timezone")
    start = datetime(2030, 11, 3, 1, 30, tzinfo=ZoneInfo("America/New_York"), fold=1)
    end = start + timedelta(hours=1)
    created = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(
            application["id"],
            scheduled_start=start.isoformat(),
            scheduled_end=end.isoformat(),
        ),
    )
    assert created.status_code == 201, created.text

    interview_id = created.json()["id"]
    detail = client.get(
        f"/api/v1/interviews/{interview_id}",
        headers=auth(token),
    ).json()
    list_item = client.get(
        "/api/v1/interviews/",
        headers=auth(token),
    ).json()["interviews"][0]
    assert detail["timezone"] == "America/New_York"
    assert datetime.fromisoformat(detail["scheduled_start"]).astimezone(UTC) == (
        start.astimezone(UTC)
    )
    assert detail["scheduled_start"] == list_item["scheduled_start"]


def test_interview_database_failure_rolls_back_interview_and_activity(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "interview-rollback@example.com")
    application = create_application(client, token, "rollback")

    def fail_commit(_session: Session) -> None:
        del _session
        raise SQLAlchemyError("injected database error")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post(
        "/api/v1/interviews/",
        headers=auth(token),
        json=schedule_payload(application["id"]),
    )
    monkeypatch.undo()

    assert response.status_code == 503
    assert client.get("/api/v1/interviews/", headers=auth(token)).json()["total"] == 0
    events = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    assert [item["event_type"] for item in events] == ["application_created"]


def test_interview_query_requires_authentication_and_valid_parameters(
    client: TestClient,
) -> None:
    assert client.get("/api/v1/interviews/").status_code == 401
    token = register_and_login(client, "interview-query@example.com")
    assert client.get(
        "/api/v1/interviews/?status=unknown",
        headers=auth(token),
    ).status_code == 422
    assert client.get(
        "/api/v1/interviews/?limit=101",
        headers=auth(token),
    ).status_code == 422

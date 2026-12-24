from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Reminder Test User",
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
            "description": "Reminder test job.",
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


def reminder_payload(application_id: int | None = None, **overrides) -> dict:
    payload = {
        "application_id": application_id,
        "title": "Follow up with recruiter",
        "description": "Ask about the interview process.",
        "reminder_type": "recruiter_follow_up",
        "remind_at": "2030-03-10T09:00:00-04:00",
        "timezone": "America/New_York",
    }
    if application_id is None:
        payload.pop("application_id")
    payload.update(overrides)
    return payload


def test_reminder_create_validation_and_application_ownership(
    client: TestClient,
) -> None:
    owner = register_and_login(client, "reminder-owner@example.com")
    other = register_and_login(client, "reminder-other@example.com")
    application = create_application(client, owner, "owned")

    client.cookies.clear()
    assert client.post("/api/v1/reminders/", json=reminder_payload()).status_code == 401
    created = client.post(
        "/api/v1/reminders/",
        headers=auth(owner),
        json=reminder_payload(application["id"]),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["application_id"] == application["id"]
    assert body["application"]["company"] == "Company owned"
    assert body["status"] == "pending"
    assert body["timezone"] == "America/New_York"
    assert "user_id" not in body

    assert client.post(
        "/api/v1/reminders/",
        headers=auth(other),
        json=reminder_payload(application["id"]),
    ).status_code == 404

    invalid_payloads = [
        reminder_payload(reminder_type="phone"),
        reminder_payload(timezone="Mars/Olympus"),
        reminder_payload(remind_at="2030-03-10T09:00:00"),
        reminder_payload(remind_at="2030-03-10T09:00:00+00:00"),
        reminder_payload(title=" "),
        reminder_payload(user_id=999),
    ]
    for payload in invalid_payloads:
        response = client.post(
            "/api/v1/reminders/",
            headers=auth(owner),
            json=payload,
        )
        assert response.status_code == 422, response.text


def test_reminder_list_filters_pagination_and_application_route(
    client: TestClient,
) -> None:
    token = register_and_login(client, "reminder-list@example.com")
    application = create_application(client, token, "list")
    past = reminder_payload(
        application["id"],
        title="Past reminder",
        remind_at="2020-03-10T09:00:00-04:00",
    )
    future = reminder_payload(
        application["id"],
        title="Future reminder",
        reminder_type="interview_preparation",
        remind_at="2030-03-10T09:00:00-04:00",
    )
    first = client.post("/api/v1/reminders/", headers=auth(token), json=past)
    second = client.post("/api/v1/reminders/", headers=auth(token), json=future)
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text

    upcoming = client.get(
        "/api/v1/reminders/upcoming",
        headers=auth(token),
    ).json()
    overdue = client.get(
        "/api/v1/reminders/overdue",
        headers=auth(token),
    ).json()
    assert [item["title"] for item in upcoming["reminders"]] == ["Future reminder"]
    assert [item["title"] for item in overdue["reminders"]] == ["Past reminder"]

    page = client.get(
        "/api/v1/reminders/?state=all&sort=desc&limit=1&offset=0",
        headers=auth(token),
    ).json()
    assert page["total"] == 2
    assert len(page["reminders"]) == 1
    filtered = client.get(
        "/api/v1/reminders/?reminder_type=interview_preparation",
        headers=auth(token),
    ).json()
    assert filtered["total"] == 1

    nested = client.get(
        f"/api/v1/applications/{application['id']}/reminders/",
        headers=auth(token),
    )
    assert nested.status_code == 200
    assert nested.json()["total"] == 2
    assert client.get(
        "/api/v1/reminders/?state=invalid",
        headers=auth(token),
    ).status_code == 422


def test_reminder_snooze_restore_and_activity_are_idempotent(
    client: TestClient,
) -> None:
    token = register_and_login(client, "reminder-snooze@example.com")
    application = create_application(client, token, "snooze")
    created = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(
            application["id"],
            remind_at="2020-03-10T09:00:00-04:00",
        ),
    )
    reminder_id = created.json()["id"]
    snooze_body = {"snoozed_until": "2030-03-12T09:00:00-04:00"}

    snoozed = client.post(
        f"/api/v1/reminders/{reminder_id}/snooze",
        headers=auth(token),
        json=snooze_body,
    )
    assert snoozed.status_code == 200, snoozed.text
    assert snoozed.json()["state"] == "snoozed"
    event_count = len(
        client.get(
            f"/api/v1/applications/{application['id']}/activity",
            headers=auth(token),
        ).json()["activities"]
    )
    same = client.post(
        f"/api/v1/reminders/{reminder_id}/snooze",
        headers=auth(token),
        json=snooze_body,
    )
    assert same.status_code == 200
    events_after_repeat = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    assert len(events_after_repeat) == event_count

    restored = client.post(
        f"/api/v1/reminders/{reminder_id}/restore",
        headers=auth(token),
    )
    assert restored.status_code == 200
    assert restored.json()["snoozed_until"] is None
    activity = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    reminder_events = [
        item
        for item in activity
        if item["event_type"] == "reminder_rescheduled"
    ]
    assert len(reminder_events) == 2
    events_by_action = {
        item["event_metadata"]["action"]: item
        for item in reminder_events
    }
    assert events_by_action["snoozed"]["event_metadata"]["reminder_id"] == reminder_id
    assert events_by_action["restored"]["event_metadata"]["reminder_id"] == reminder_id

    invalid_snooze = client.post(
        f"/api/v1/reminders/{reminder_id}/snooze",
        headers=auth(token),
        json={"snoozed_until": "2030-03-12T09:00:00+00:00"},
    )
    assert invalid_snooze.status_code == 422


def test_reminder_complete_cancel_and_delete_preserve_history(
    client: TestClient,
) -> None:
    token = register_and_login(client, "reminder-actions@example.com")
    application = create_application(client, token, "actions")
    complete_id = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(application["id"]),
    ).json()["id"]
    cancel_id = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(
            application["id"],
            title="Cancel me",
            remind_at="2020-03-10T09:00:00-04:00",
        ),
    ).json()["id"]

    completed = client.post(
        f"/api/v1/reminders/{complete_id}/complete",
        headers=auth(token),
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["completed_at"] is not None
    assert client.post(
        f"/api/v1/reminders/{complete_id}/complete",
        headers=auth(token),
    ).status_code == 200
    assert client.post(
        f"/api/v1/reminders/{complete_id}/cancel",
        headers=auth(token),
    ).status_code == 409

    deleted = client.delete(
        f"/api/v1/reminders/{cancel_id}",
        headers=auth(token),
    )
    assert deleted.status_code == 204
    assert client.get(
        f"/api/v1/reminders/{cancel_id}",
        headers=auth(token),
    ).json()["status"] == "cancelled"
    states = client.get(
        "/api/v1/reminders/?state=all",
        headers=auth(token),
    ).json()["reminders"]
    assert {item["status"] for item in states} == {"completed", "cancelled"}
    activities = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    events = [item["event_type"] for item in activities]
    assert events.count("reminder_completed") == 1
    assert events.count("reminder_cancelled") == 1


def test_due_notification_feed_is_deterministic_and_does_not_claim_delivery(
    client: TestClient,
) -> None:
    token = register_and_login(client, "reminder-notifications@example.com")
    client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(
            remind_at="2020-03-10T09:00:00-04:00",
        ),
    )
    first = client.get(
        "/api/v1/reminders/notifications",
        headers=auth(token),
    ).json()
    second = client.get(
        "/api/v1/reminders/notifications",
        headers=auth(token),
    ).json()
    assert first["total"] == 1
    assert second["total"] == 1
    assert first["notifications"][0]["notification_id"] == (
        second["notifications"][0]["notification_id"]
    )
    assert first["delivered"] is False


def test_reminder_cross_user_actions_and_application_reminder_list(
    client: TestClient,
) -> None:
    owner = register_and_login(client, "reminder-private-owner@example.com")
    other = register_and_login(client, "reminder-private-other@example.com")
    application = create_application(client, owner, "private")
    created = client.post(
        "/api/v1/reminders/",
        headers=auth(owner),
        json=reminder_payload(application["id"]),
    )
    reminder_id = created.json()["id"]
    assert client.get(
        f"/api/v1/reminders/{reminder_id}",
        headers=auth(other),
    ).status_code == 404
    assert client.patch(
        f"/api/v1/reminders/{reminder_id}",
        headers=auth(other),
        json={"title": "Changed"},
    ).status_code == 404
    assert client.post(
        f"/api/v1/reminders/{reminder_id}/complete",
        headers=auth(other),
    ).status_code == 404
    assert client.post(
        f"/api/v1/reminders/{reminder_id}/snooze",
        headers=auth(other),
        json={"snoozed_until": "2030-03-12T09:00:00-04:00"},
    ).status_code == 404
    assert client.delete(
        f"/api/v1/reminders/{reminder_id}",
        headers=auth(other),
    ).status_code == 404
    assert client.get(
        f"/api/v1/applications/{application['id']}/reminders/",
        headers=auth(other),
    ).status_code == 404
    assert client.get(
        "/api/v1/reminders/",
        headers=auth(other),
    ).json()["total"] == 0


def test_reminder_due_boundary_and_timezone_reload(
    client: TestClient,
    monkeypatch,
) -> None:
    import app.services.reminders as reminder_service

    fixed_now = datetime(2030, 3, 10, 13, 0, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz else fixed_now.replace(tzinfo=None)

    monkeypatch.setattr(reminder_service, "datetime", FrozenDateTime)
    token = register_and_login(client, "reminder-boundary@example.com")
    created = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(
            remind_at="2030-03-10T09:00:00-04:00",
        ),
    )
    assert created.status_code == 201, created.text
    assert created.json()["state"] == "due"
    due = client.get("/api/v1/reminders/?state=due", headers=auth(token))
    assert due.status_code == 200
    assert due.json()["total"] == 1
    detail = client.get(
        f"/api/v1/reminders/{created.json()['id']}",
        headers=auth(token),
    ).json()
    assert detail["timezone"] == "America/New_York"
    assert datetime.fromisoformat(detail["remind_at"]).astimezone(UTC) == fixed_now


def test_reminder_database_failure_rolls_back_record_and_activity(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "reminder-rollback@example.com")
    application = create_application(client, token, "rollback")

    def fail_commit(_session: Session) -> None:
        del _session
        raise SQLAlchemyError("injected database error")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post(
        "/api/v1/reminders/",
        headers=auth(token),
        json=reminder_payload(application["id"]),
    )
    monkeypatch.undo()

    assert response.status_code == 503
    assert client.get(
        "/api/v1/reminders/",
        headers=auth(token),
    ).json()["total"] == 0
    activities = client.get(
        f"/api/v1/applications/{application['id']}/activity",
        headers=auth(token),
    ).json()["activities"]
    assert [item["event_type"] for item in activities] == ["application_created"]

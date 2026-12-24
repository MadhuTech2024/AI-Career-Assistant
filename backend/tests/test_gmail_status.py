from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.models import GmailAccount


def _register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Gmail Status User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert registration.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_gmail_account(client: TestClient, user_id: int) -> datetime:
    connected_at = datetime.now(timezone.utc)
    db = client.app.state.test_session_factory()
    try:
        db.add(
            GmailAccount(
                user_id=user_id,
                encrypted_refresh_token=b"opaque encrypted test value",
                nonce=b"n" * 12,
                key_version="test-v1",
                granted_scopes=["https://www.googleapis.com/auth/gmail.compose"],
                connected_at=connected_at,
                updated_at=connected_at,
            )
        )
        db.commit()
        return connected_at
    finally:
        db.close()


def test_gmail_status_returns_only_safe_connected_metadata(
    client: TestClient,
) -> None:
    token = _register_and_login(client, "gmail-status-connected@example.com")
    user_id = client.get(
        "/api/v1/auth/me",
        headers=_auth(token),
    ).json()["id"]
    _create_gmail_account(client, user_id)

    response = client.get("/api/v1/gmail/status", headers=_auth(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"connected", "email", "connected_at"}
    assert body["connected"] is True
    assert body["email"] is None
    assert body["connected_at"] is not None
    assert "opaque encrypted test value" not in response.text
    assert "nonce" not in response.text
    assert "refresh_token" not in response.text


def test_gmail_status_returns_disconnected_without_account(
    client: TestClient,
) -> None:
    token = _register_and_login(client, "gmail-status-disconnected@example.com")

    response = client.get("/api/v1/gmail/status", headers=_auth(token))

    assert response.status_code == 200
    assert response.json() == {
        "connected": False,
        "email": None,
        "connected_at": None,
    }


def test_gmail_status_requires_valid_jwt(client: TestClient) -> None:
    assert client.get("/api/v1/gmail/status").status_code == 401
    assert client.get(
        "/api/v1/gmail/status",
        headers=_auth("invalid-token"),
    ).status_code == 401


def test_gmail_status_isolated_to_authenticated_user(
    client: TestClient,
) -> None:
    owner_token = _register_and_login(
        client,
        "gmail-status-owner@example.com",
    )
    other_token = _register_and_login(
        client,
        "gmail-status-other@example.com",
    )
    owner_id = client.get(
        "/api/v1/auth/me",
        headers=_auth(owner_token),
    ).json()["id"]
    _create_gmail_account(client, owner_id)

    other_response = client.get(
        f"/api/v1/gmail/status?user_id={owner_id}",
        headers=_auth(other_token),
    )

    assert other_response.status_code == 200
    assert other_response.json() == {
        "connected": False,
        "email": None,
        "connected_at": None,
    }


def test_gmail_account_disconnect_removes_only_owned_connection(
    client: TestClient,
) -> None:
    owner_token = _register_and_login(
        client,
        "gmail-disconnect-owner@example.com",
    )
    owner_id = client.get(
        "/api/v1/auth/me",
        headers=_auth(owner_token),
    ).json()["id"]
    _create_gmail_account(client, owner_id)

    response = client.delete(
        "/api/v1/gmail/account",
        headers=_auth(owner_token),
    )

    assert response.status_code == 200
    assert response.json() == {"success": True, "disconnected": True}

    status_response = client.get(
        "/api/v1/gmail/status",
        headers=_auth(owner_token),
    )
    assert status_response.json()["connected"] is False


def test_gmail_account_disconnect_requires_authentication(
    client: TestClient,
) -> None:
    response = client.delete("/api/v1/gmail/account")

    assert response.status_code == 401

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import User

REGISTER_PAYLOAD = {
    "full_name": "Alex Morgan",
    "email": "Alex.Morgan@example.com",
    "password": "a-very-secure-password",
}


def test_registration_creates_user_and_returns_safe_profile(
    client: TestClient,
) -> None:
    response = client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    profile = response.json()
    assert profile["full_name"] == "Alex Morgan"
    assert profile["email"] == "alex.morgan@example.com"
    assert profile["id"] > 0
    assert "hashed_password" not in profile
    assert "password" not in profile

    with client.app.state.test_session_factory() as db:
        user = db.scalar(
            select(User).where(User.email == "alex.morgan@example.com")
        )
        assert user is not None
        assert user.hashed_password != REGISTER_PAYLOAD["password"]
        assert user.hashed_password.startswith("$2")


def test_duplicate_registration_is_case_insensitive(client: TestClient) -> None:
    first = client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    duplicate_payload = {
        **REGISTER_PAYLOAD,
        "email": "ALEX.MORGAN@EXAMPLE.COM",
    }

    duplicate = client.post(
        "/api/v1/auth/register",
        json=duplicate_payload,
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "http_error"
    assert "password" not in duplicate.text.lower()


def test_registration_validates_email_and_password(
    client: TestClient,
) -> None:
    invalid_email = client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "email": "not-an-email"},
    )
    weak_password = client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "password": "short"},
    )
    oversized_utf8_password = client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "password": "é" * 37},
    )

    assert invalid_email.status_code == 422
    assert invalid_email.json()["error"]["code"] == "validation_error"
    assert weak_password.status_code == 422
    assert oversized_utf8_password.status_code == 422


def test_login_returns_bearer_token(client: TestClient) -> None:
    registration = client.post(
        "/api/v1/auth/register",
        json=REGISTER_PAYLOAD,
    )
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "ALEX.MORGAN@example.com",
            "password": REGISTER_PAYLOAD["password"],
        },
    )

    assert registration.status_code == 201
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["expires_in"] == 1800
    assert response.json()["access_token"]
    assert "hashed_password" not in response.text


def test_login_rejects_incorrect_password(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": "a-different-secure-password",
        },
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["message"] == "Invalid email or password."


def test_current_user_endpoint_requires_valid_token(
    client: TestClient,
) -> None:
    missing_token = client.get("/api/v1/auth/me")
    invalid_token = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )

    assert missing_token.status_code == 401
    assert invalid_token.status_code == 401
    assert missing_token.json()["error"]["code"] == "http_error"
    assert invalid_token.headers["www-authenticate"] == "Bearer"


def test_current_user_endpoint_returns_authenticated_profile(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    token = login_response.json()["access_token"]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "alex.morgan@example.com"
    assert response.json()["full_name"] == "Alex Morgan"
    assert "hashed_password" not in response.json()


def test_current_user_rejects_token_with_invalid_signature(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    token = login_response.json()["access_token"]
    token_parts = token.split(".")
    signature_start = token_parts[2][0]
    token_parts[2] = ("a" if signature_start != "a" else "b") + token_parts[2][1:]
    invalid_token = ".".join(token_parts)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {invalid_token}"},
    )

    assert response.status_code == 401


def test_current_user_rejects_token_for_deleted_user(
    client: TestClient,
) -> None:
    registration = client.post(
        "/api/v1/auth/register",
        json=REGISTER_PAYLOAD,
    )
    user_id = registration.json()["id"]
    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    token = login_response.json()["access_token"]

    with client.app.state.test_session_factory() as db:
        user = db.get(User, user_id)
        assert user is not None
        db.delete(user)
        db.commit()

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401

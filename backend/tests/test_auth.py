from fastapi.testclient import TestClient
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError

from app.core.config import get_settings
from app.models import AuthSession, PasswordResetToken, User
from app.core.security import hash_refresh_token, verify_password
from app.services.password_reset import PasswordResetDelivery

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
        assert db.scalar(
            select(AuthSession).where(AuthSession.user_id == user.id)
        ) is None
    assert "access_token=" not in response.headers.get("set-cookie", "")


def test_registration_normalizes_email_before_persistence(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "email": "  Alex.Morgan+New@Example.COM  ",
        },
    )

    assert response.status_code == 201
    assert response.json()["email"] == "alex.morgan+new@example.com"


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


def test_login_rejects_nonexistent_email(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "unknown@example.com",
            "password": "a-secure-test-password",
        },
    )

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password."


def test_login_failure_logs_are_sanitized_and_diagnostic(
    client: TestClient,
    caplog,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    caplog.set_level("INFO", logger="app.services.auth")

    client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": "wrong-password-not-for-logs",
        },
    )
    client.post(
        "/api/v1/auth/login",
        json={
            "email": "unknown-auth-log@example.com",
            "password": "another-wrong-password-not-for-logs",
        },
    )

    assert "password verification failed" in caplog.text
    assert "account lookup found no match" in caplog.text
    assert REGISTER_PAYLOAD["email"] not in caplog.text
    assert "unknown-auth-log@example.com" not in caplog.text
    assert "wrong-password-not-for-logs" not in caplog.text


def test_login_accepts_existing_bcrypt_hash_format(
    client: TestClient,
) -> None:
    password = "legacy-compatible-test-password"
    legacy_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(rounds=12, prefix=b"2a"),
    ).decode("ascii")
    with client.app.state.test_session_factory() as db:
        db.add(
            User(
                full_name="Existing User",
                email="existing@example.com",
                hashed_password=legacy_hash,
            )
        )
        db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "EXISTING@example.com", "password": password},
    )

    assert verify_password(password, legacy_hash)
    assert response.status_code == 200
    assert response.json()["access_token"]


def test_login_returns_429_after_repeated_failures(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    last_response = None
    for _ in range(6):
        last_response = client.post(
            "/api/v1/auth/login",
            json={
                "email": REGISTER_PAYLOAD["email"],
                "password": "wrong-password",
            },
        )

    assert last_response is not None
    assert last_response.status_code == 429
    assert last_response.json()["error"]["code"] == "too_many_requests"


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


def test_login_sets_http_only_refresh_and_csrf_cookies(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )

    assert response.status_code == 200
    set_cookie = response.headers.get("set-cookie", "")
    assert "access_token=" in set_cookie
    assert "refresh_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "csrf_token=" in set_cookie
    assert "samesite=lax" in set_cookie.lower()


def test_logout_requires_csrf_and_revokes_the_session(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    refresh_hash = hash_refresh_token(login.cookies["refresh_token"])

    missing_csrf = client.post("/api/v1/auth/logout", json={})
    assert missing_csrf.status_code == 403

    logout = client.post(
        "/api/v1/auth/logout",
        json={},
        headers={"X-CSRF-Token": login.cookies["csrf_token"]},
    )

    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    with client.app.state.test_session_factory() as db:
        session = db.scalar(
            select(AuthSession).where(AuthSession.token_hash == refresh_hash)
        )
        assert session is not None
        assert session.revoked_at is not None


def test_refresh_rotates_token_and_reuse_is_rejected(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    original_refresh = login.cookies["refresh_token"]
    csrf = login.cookies["csrf_token"]
    headers = {"X-CSRF-Token": csrf}

    first_refresh = client.post(
        "/api/v1/auth/refresh",
        headers=headers,
    )
    assert first_refresh.status_code == 200

    rotated_csrf = first_refresh.cookies["csrf_token"]
    client.cookies.set("refresh_token", original_refresh)
    reused_refresh = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": rotated_csrf},
    )
    assert reused_refresh.status_code == 401


def test_refresh_restores_session_after_access_token_expires(
    client: TestClient,
) -> None:
    registration = client.post(
        "/api/v1/auth/register",
        json=REGISTER_PAYLOAD,
    )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    settings = get_settings()
    now = datetime.now(UTC)
    expired_access_token = jwt.encode(
        {
            "sub": str(registration.json()["id"]),
            "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(minutes=1),
        },
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_access_token}"},
    ).status_code == 401
    refresh = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": login.cookies["csrf_token"]},
    )

    assert refresh.status_code == 200
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refresh.json()['access_token']}"},
    ).status_code == 200


def test_password_reset_is_single_use_and_revokes_sessions(
    client: TestClient,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    client.post(
        "/api/v1/auth/login",
        json={
            "email": REGISTER_PAYLOAD["email"],
            "password": REGISTER_PAYLOAD["password"],
        },
    )
    forgot = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": REGISTER_PAYLOAD["email"]},
    )
    assert forgot.status_code == 200

    raw_token = "a-reset-token-with-more-than-32-characters"
    with client.app.state.test_session_factory() as db:
        user = db.scalar(
            select(User).where(User.email == "alex.morgan@example.com")
        )
        assert user is not None
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=sha256(raw_token.encode("utf-8")).hexdigest(),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": raw_token,
            "password": "a-new-secure-password",
        },
    )
    assert reset.status_code == 200
    with client.app.state.test_session_factory() as db:
        user = db.scalar(
            select(User).where(User.email == "alex.morgan@example.com")
        )
        assert user is not None
        sessions = db.scalars(
            select(AuthSession).where(AuthSession.user_id == user.id)
        ).all()
        assert sessions
        assert all(session.revoked_at is not None for session in sessions)

    reused = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": raw_token,
            "password": "another-secure-password",
        },
    )
    assert reused.status_code == 400


def test_password_reset_email_status_is_safe_and_not_secretive(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/password-reset-email/status")

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] in {"disabled", "smtp", "resend_api"}
    assert isinstance(body["configured"], bool)
    assert isinstance(body["https_fallback_available"], bool)
    assert "smtp_password" not in response.text.lower()
    assert "resend_api_key" not in response.text.lower()


def test_ai_status_is_safe_and_exposes_no_secrets(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/ai/status")

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "gemini"
    assert isinstance(body["configured"], bool)
    assert isinstance(body["model"], str)
    assert "api_key" not in response.text.lower()


def test_forgot_password_logs_sanitized_delivery_failure_and_keeps_safe_response(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    class FailedProvider:
        def deliver(self, **_kwargs) -> PasswordResetDelivery:
            return PasswordResetDelivery(
                accepted=False,
                provider="smtp",
                message="SMTP delivery failed.",
                error_category="authentication",
            )

    monkeypatch.setattr(
        "app.api.v1.endpoints.auth.get_password_reset_email_provider",
        lambda _settings: FailedProvider(),
    )
    caplog.set_level("WARNING", logger="app.api.v1.endpoints.auth")

    response = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": REGISTER_PAYLOAD["email"]},
    )

    assert response.status_code == 200
    assert response.json()["message"].startswith(
        "If an account exists for that email"
    )
    record = next(
        record
        for record in caplog.records
        if record.getMessage().startswith("password_reset_email_delivery ")
    )
    assert "provider=smtp" in record.getMessage()
    assert "success=False" in record.getMessage()
    assert "error_category=authentication" in record.getMessage()
    assert record.provider == "smtp"
    assert record.operation == "send_password_reset_email"
    assert record.success is False
    assert record.error_category == "authentication"
    assert REGISTER_PAYLOAD["email"] not in caplog.text
    assert "reset_token" not in caplog.text.lower()


def test_missing_auth_schema_returns_safe_database_error(
    client: TestClient,
    monkeypatch,
) -> None:
    def missing_rate_limit_table(*_args, **_kwargs):
        raise ProgrammingError(
            "SELECT auth_rate_limit_windows",
            {},
            Exception("relation does not exist"),
        )

    monkeypatch.setattr(
        "app.api.v1.endpoints.auth.registration_is_limited",
        missing_rate_limit_table,
    )

    response = client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "auth_rate_limit_windows" not in response.text
    assert "relation does not exist" not in response.text


def test_forgot_password_requests_are_rate_limited(
    client: TestClient,
) -> None:
    for index in range(6):
        response = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": f"reset-rate-{index}@example.com"},
        )
        assert response.status_code in {200, 429}

    assert response.status_code == 429

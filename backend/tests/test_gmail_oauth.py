from datetime import datetime, timedelta, timezone
import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.integrations.gmail.oauth import (
    GMAIL_COMPOSE_SCOPE,
    GmailOAuthConfigurationError,
    consume_gmail_oauth_state,
    create_gmail_authorization_url,
    derive_gmail_pkce_verifier,
)
from app.models import GmailOAuthState


def _register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Gmail OAuth User",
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


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": "sqlite+pysqlite:///:memory:",
        "jwt_secret": "test-only-signing-secret-not-for-production-123456",
        "google_client_id": "test-client-id.apps.googleusercontent.com",
        "google_client_secret": "test-only-google-client-secret",
        "google_redirect_uri": (
            "http://localhost:8000/api/v1/gmail/oauth/callback"
        ),
        "gmail_oauth_pkce_secret": "test-only-pkce-secret-at-least-32-bytes",
    }
    values.update(overrides)
    return Settings(**values)


def test_gmail_oauth_start_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/gmail/oauth/start")
    invalid_token_response = client.get(
        "/api/v1/gmail/oauth/start",
        headers=_auth("invalid-token"),
    )

    assert response.status_code == 401
    assert invalid_token_response.status_code == 401


def test_gmail_oauth_start_persists_hashed_user_state(
    client: TestClient,
    monkeypatch,
) -> None:
    owner_token = _register_and_login(client, "gmail-owner@example.com")
    other_token = _register_and_login(client, "gmail-other@example.com")
    owner_profile = client.get(
        "/api/v1/auth/me",
        headers=_auth(owner_token),
    ).json()
    other_profile = client.get(
        "/api/v1/auth/me",
        headers=_auth(other_token),
    ).json()
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.get_settings",
        lambda: _settings(),
    )

    response = client.get(
        "/api/v1/gmail/oauth/start",
        headers=_auth(owner_token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert set(body) == {"status", "authorization_url"}

    query = parse_qs(urlsplit(body["authorization_url"]).query)
    raw_state = query["state"][0]
    assert len(raw_state) >= 43
    assert query["client_id"] == [
        "test-client-id.apps.googleusercontent.com"
    ]
    assert query["redirect_uri"] == [
        "http://localhost:8000/api/v1/gmail/oauth/callback"
    ]
    assert query["scope"] == [GMAIL_COMPOSE_SCOPE]
    assert query["response_type"] == ["code"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert "include_granted_scopes" not in query
    assert "test-only-google-client-secret" not in body["authorization_url"]
    verifier = derive_gmail_pkce_verifier(raw_state, _settings())
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert 43 <= len(verifier) <= 128
    assert query["code_challenge"] == [expected_challenge]
    assert query["code_challenge_method"] == ["S256"]

    db = client.app.state.test_session_factory()
    try:
        rows = list(db.scalars(select(GmailOAuthState)))
        assert len(rows) == 1
        assert rows[0].user_id == owner_profile["id"]
        assert rows[0].state_hash == hashlib.sha256(
            raw_state.encode("ascii")
        ).hexdigest()
        assert raw_state not in rows[0].state_hash
        expires_at = rows[0].expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        expiry_delta = expires_at - now
        assert timedelta(minutes=9, seconds=59) <= expiry_delta
        assert expiry_delta <= timedelta(minutes=10, seconds=1)
        assert rows[0].consumed_at is None

        user_id = rows[0].user_id
        assert consume_gmail_oauth_state(db, raw_state, now=now) == user_id
        assert consume_gmail_oauth_state(db, raw_state, now=now) is None
        db.refresh(rows[0])
        assert rows[0].consumed_at is not None
    finally:
        db.close()

    other_response = client.get(
        "/api/v1/gmail/oauth/start",
        headers=_auth(other_token),
    )
    assert other_response.status_code == 200
    other_state = parse_qs(
        urlsplit(other_response.json()["authorization_url"]).query
    )["state"][0]
    assert other_state != raw_state
    db = client.app.state.test_session_factory()
    try:
        other_state_hash = hashlib.sha256(
            other_state.encode("ascii")
        ).hexdigest()
        other_state_row = db.scalar(
            select(GmailOAuthState).where(
                GmailOAuthState.state_hash == other_state_hash
            )
        )
        assert other_state_row is not None
        assert other_state_row.user_id == other_profile["id"]
    finally:
        db.close()


def test_gmail_oauth_state_expiration_is_enforced(client: TestClient) -> None:
    token = _register_and_login(client, "gmail-expired@example.com")
    user_id = client.get(
        "/api/v1/auth/me",
        headers=_auth(token),
    ).json()["id"]
    now = datetime.now(timezone.utc)
    db = client.app.state.test_session_factory()
    try:
        authorization_url = create_gmail_authorization_url(
            db,
            user_id,
            _settings(),
            now=now,
        )
        state = parse_qs(urlsplit(authorization_url).query)["state"][0]
        assert consume_gmail_oauth_state(
            db,
            state,
            now=now + timedelta(minutes=10),
        ) is None
    finally:
        db.close()


def test_gmail_oauth_start_reports_missing_configuration(
    client: TestClient,
    monkeypatch,
) -> None:
    token = _register_and_login(client, "gmail-unconfigured@example.com")
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.get_settings",
        lambda: _settings(google_client_secret=None),
    )

    response = client.get(
        "/api/v1/gmail/oauth/start",
        headers=_auth(token),
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "gmail_oauth_not_configured"
    assert "client-secret" not in response.text


def test_pkce_verifier_is_deterministic_and_bound_to_state_and_secret() -> None:
    state = "fixed-test-state"
    first_settings = _settings()
    same = derive_gmail_pkce_verifier(state, first_settings)

    assert derive_gmail_pkce_verifier(state, first_settings) == same
    assert derive_gmail_pkce_verifier(
        "different-test-state",
        first_settings,
    ) != same
    assert derive_gmail_pkce_verifier(
        state,
        _settings(gmail_oauth_pkce_secret="another-pkce-secret-of-at-least-32-bytes"),
    ) != same


def test_pkce_configuration_rejects_missing_or_short_secret() -> None:
    with pytest.raises(ValidationError):
        _settings(gmail_oauth_pkce_secret="short")

    missing = _settings(gmail_oauth_pkce_secret=None)
    with pytest.raises(GmailOAuthConfigurationError):
        derive_gmail_pkce_verifier("valid-state", missing)

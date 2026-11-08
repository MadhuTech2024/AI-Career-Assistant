import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.integrations.gmail.oauth import (
    GMAIL_COMPOSE_SCOPE,
    GmailOAuthConfigurationError,
    GmailOAuthExchangeError,
    GmailOAuthGrant,
    consume_gmail_oauth_state,
    derive_gmail_pkce_verifier,
    exchange_gmail_authorization_code,
)
from app.models import GmailAccount, GmailOAuthState
from app.services.gmail_credentials import (
    GmailCredentialConfigurationError,
    GmailCredentialDecryptionError,
    decrypt_refresh_token,
    upsert_gmail_credential,
)

FRONTEND_RETURN_URL = "http://localhost:5173/profile"
CALLBACK_URL = "/api/v1/gmail/oauth/callback"


def _settings() -> Settings:
    return Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        google_client_id="test-client-id.apps.googleusercontent.com",
        google_client_secret="test-only-google-client-secret",
        google_redirect_uri=(
            "http://localhost:8000/api/v1/gmail/oauth/callback"
        ),
        gmail_oauth_pkce_secret="test-only-pkce-secret-at-least-32-bytes",
        gmail_frontend_return_url=FRONTEND_RETURN_URL,
        gmail_token_encryption_keys=json.dumps(
            {"v1": base64.b64encode(b"k" * 32).decode("ascii")}
        ),
        gmail_token_encryption_active_version="v1",
    )


def _create_user(client: TestClient, email: str) -> int:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Callback Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _seed_state(client: TestClient, user_id: int, state: str) -> None:
    db = client.app.state.test_session_factory()
    try:
        db.add(
            GmailOAuthState(
                user_id=user_id,
                state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )
        )
        db.commit()
    finally:
        db.close()


def _install_settings(monkeypatch) -> Settings:
    settings = _settings()
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.get_settings",
        lambda: settings,
    )
    return settings


def _success_grant(
    code: str,
    _state: str,
    settings: Settings,
) -> GmailOAuthGrant:
    assert code == "test-authorization-code"
    assert settings.google_client_id == "test-client-id.apps.googleusercontent.com"
    return GmailOAuthGrant(
        refresh_token="dummy-refresh-token",
        granted_scopes=(GMAIL_COMPOSE_SCOPE,),
    )


def _redirect_result(response) -> str:
    assert response.status_code == 303
    location = response.headers["location"]
    parsed = urlsplit(location)
    assert (parsed.scheme, parsed.netloc, parsed.path) == (
        "http",
        "localhost:5173",
        "/profile",
    )
    assert parsed.fragment == ""
    return parse_qs(parsed.query)["gmail_oauth"][0]


def _callback(client: TestClient, **kwargs):
    return client.get(CALLBACK_URL, follow_redirects=False, **kwargs)


def _assert_diagnostic(caplog, category: str, *sensitive_values: str) -> None:
    records = [
        record
        for record in caplog.records
        if hasattr(record, "diagnostic_category")
    ]
    assert records
    assert records[-1].diagnostic_category == category
    assert records[-1].getMessage() == (
        f"Gmail OAuth callback failed: {category}"
    )
    for value in sensitive_values:
        assert value not in caplog.text


def test_callback_success_encrypts_token_and_returns_safe_redirect(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-first@example.com")
    state = "private-oauth-state-first"
    code = "private-authorization-code-first"
    _seed_state(client, user_id, state)
    settings = _install_settings(monkeypatch)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        _success_grant,
    )

    response = _callback(
        client,
        params={"code": "test-authorization-code", "state": state},
    )

    assert _redirect_result(response) == "connected"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert all(
        secret not in response.text + response.headers["location"]
        for secret in (
            "dummy-refresh-token",
            code,
            state,
            "test-only-google-client-secret",
        )
    )
    db = client.app.state.test_session_factory()
    try:
        account = db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user_id)
        )
        assert account is not None
        assert account.user_id == user_id
        assert b"dummy-refresh-token" not in account.encrypted_refresh_token
        assert decrypt_refresh_token(account, user_id, settings) == (
            "dummy-refresh-token"
        )
    finally:
        db.close()
    assert state not in caplog.text
    assert code not in caplog.text
    assert "dummy-refresh-token" not in caplog.text
    assert not [
        record
        for record in caplog.records
        if hasattr(record, "diagnostic_category")
    ]


def test_callback_uses_state_owner_not_client_user_id(
    client: TestClient,
    monkeypatch,
) -> None:
    state_owner = _create_user(client, "gmail-callback-state-owner@example.com")
    other_user = _create_user(client, "gmail-callback-other@example.com")
    state = "state-owned-by-first-user"
    _seed_state(client, state_owner, state)
    _install_settings(monkeypatch)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        _success_grant,
    )

    response = _callback(
        client,
        params={
            "code": "test-authorization-code",
            "state": state,
            "user_id": str(other_user),
        },
    )

    assert _redirect_result(response) == "connected"
    db = client.app.state.test_session_factory()
    try:
        assert db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == state_owner)
        )
        assert db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == other_user)
        ) is None
    finally:
        db.close()


def test_callback_rejects_missing_invalid_expired_and_replayed_states(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-invalid-state@example.com")
    _install_settings(monkeypatch)

    assert _redirect_result(_callback(client)) == "error"
    assert _redirect_result(
        _callback(client, params={"code": "test-code", "state": "unknown"})
    ) == "error"

    expired_state = "expired-oauth-state"
    expired_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db = client.app.state.test_session_factory()
    try:
        db.add(
            GmailOAuthState(
                user_id=user_id,
                state_hash=hashlib.sha256(
                    expired_state.encode("utf-8")
                ).hexdigest(),
                created_at=expired_at - timedelta(minutes=5),
                expires_at=expired_at,
            )
        )
        db.commit()
    finally:
        db.close()
    assert _redirect_result(
        _callback(
            client,
            params={"code": "test-code", "state": expired_state},
        )
    ) == "error"
    replayed_state = "already-consumed-state"
    db = client.app.state.test_session_factory()
    try:
        db.add(
            GmailOAuthState(
                user_id=user_id,
                state_hash=hashlib.sha256(
                    replayed_state.encode("utf-8")
                ).hexdigest(),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                consumed_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    finally:
        db.close()
    assert _redirect_result(
        _callback(
            client,
            params={"code": "test-code", "state": replayed_state},
        )
    ) == "error"
    categories = [
        record.diagnostic_category
        for record in caplog.records
        if hasattr(record, "diagnostic_category")
    ]
    assert categories == [
        "state_invalid",
        "state_invalid",
        "state_invalid",
        "state_invalid",
    ]
    assert "unknown" not in caplog.text
    assert expired_state not in caplog.text
    assert replayed_state not in caplog.text


def test_callback_handles_google_denial_and_missing_code(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-denied@example.com")
    _install_settings(monkeypatch)
    exchange_calls: list[str] = []
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        lambda code, _state, _settings: exchange_calls.append(code),
    )
    denied_state = "google-denied-state"
    _seed_state(client, user_id, denied_state)

    denied = _callback(
        client,
        params={"state": denied_state, "error": "access_denied"},
    )
    assert _redirect_result(denied) == "error"

    missing_code_state = "missing-code-state"
    _seed_state(client, user_id, missing_code_state)
    missing_code = _callback(
        client,
        params={"state": missing_code_state},
    )
    assert _redirect_result(missing_code) == "error"
    assert exchange_calls == []
    categories = [
        record.diagnostic_category
        for record in caplog.records
        if hasattr(record, "diagnostic_category")
    ]
    assert categories == ["provider_denied", "authorization_code_missing"]
    assert denied_state not in caplog.text
    assert missing_code_state not in caplog.text
    assert "access_denied" not in caplog.text


def test_missing_fixed_frontend_url_fails_before_consuming_state(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id = _create_user(client, "gmail-callback-no-return-url@example.com")
    state = "fixed-return-url-required-state"
    _seed_state(client, user_id, state)
    settings = _install_settings(monkeypatch)
    settings.gmail_frontend_return_url = None

    response = _callback(
        client,
        params={"code": "test-code", "state": state},
    )

    assert response.status_code == 503
    db = client.app.state.test_session_factory()
    try:
        state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
        stored_state = db.scalar(
            select(GmailOAuthState).where(
                GmailOAuthState.state_hash == state_hash
            )
        )
        assert stored_state is not None
        assert stored_state.consumed_at is None
        assert db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user_id)
        ) is None
    finally:
        db.close()


def test_callback_reconnection_preserves_existing_token(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id = _create_user(client, "gmail-callback-reconnect@example.com")
    settings = _install_settings(monkeypatch)
    db = client.app.state.test_session_factory()
    try:
        upsert_gmail_credential(
            db,
            user_id,
            "existing-dummy-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            settings,
        )
    finally:
        db.close()
    state = "reconnection-state"
    _seed_state(client, user_id, state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        lambda _code, _state, _active_settings: GmailOAuthGrant(
            refresh_token=None,
            granted_scopes=(GMAIL_COMPOSE_SCOPE,),
        ),
    )

    response = _callback(
        client,
        params={"code": "test-reconnection-code", "state": state},
    )

    assert _redirect_result(response) == "connected"
    db = client.app.state.test_session_factory()
    try:
        account = db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user_id)
        )
        assert account is not None
        assert decrypt_refresh_token(account, user_id, settings) == (
            "existing-dummy-refresh-token"
        )
    finally:
        db.close()


def test_callback_rejects_missing_scope_and_first_time_refresh_token(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-missing-grant@example.com")
    _install_settings(monkeypatch)
    missing_scope_state = "missing-scope-state"
    _seed_state(client, user_id, missing_scope_state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        lambda _code, _state, _settings: GmailOAuthGrant(
            refresh_token="dummy-refresh-token",
            granted_scopes=(),
        ),
    )
    assert _redirect_result(
        _callback(
            client,
            params={"code": "test-code", "state": missing_scope_state},
        )
    ) == "error"

    missing_refresh_state = "missing-first-refresh-token-state"
    _seed_state(client, user_id, missing_refresh_state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        lambda _code, _state, _settings: GmailOAuthGrant(
            refresh_token=None,
            granted_scopes=(GMAIL_COMPOSE_SCOPE,),
        ),
    )
    assert _redirect_result(
        _callback(
            client,
            params={"code": "test-code", "state": missing_refresh_state},
        )
    ) == "error"
    categories = [
        record.diagnostic_category
        for record in caplog.records
        if hasattr(record, "diagnostic_category")
    ]
    assert categories == [
        "scope_validation_error",
        "refresh_token_missing",
    ]
    assert missing_scope_state not in caplog.text
    assert missing_refresh_state not in caplog.text
    assert "dummy-refresh-token" not in caplog.text
    db = client.app.state.test_session_factory()
    try:
        assert db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user_id)
        ) is None
    finally:
        db.close()


def test_callback_sanitizes_provider_and_persistence_failures(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-provider-error@example.com")
    _install_settings(monkeypatch)
    provider_state = "provider-failure-state"
    _seed_state(client, user_id, provider_state)

    def provider_failure(_code, _state, _settings):
        raise GmailOAuthExchangeError("provider rejected private-code")

    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        provider_failure,
    )
    provider_response = _callback(
        client,
        params={"code": "private-code-value", "state": provider_state},
    )
    assert _redirect_result(provider_response) == "error"
    assert "private-code-value" not in provider_response.text
    assert "private-code-value" not in provider_response.headers["location"]
    assert "private-code-value" not in caplog.text
    _assert_diagnostic(
        caplog,
        "oauth_exchange_error",
        provider_state,
        "private-code-value",
    )

    caplog.clear()
    persistence_state = "persistence-failure-state"
    _seed_state(client, user_id, persistence_state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        _success_grant,
    )

    def persistence_failure(*_args, **_kwargs):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured."
        )

    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.upsert_gmail_credential",
        persistence_failure,
    )
    persistence_response = _callback(
        client,
        params={
            "code": "test-authorization-code",
            "state": persistence_state,
        },
    )
    assert _redirect_result(persistence_response) == "error"
    assert "dummy-refresh-token" not in persistence_response.text
    assert "dummy-refresh-token" not in caplog.text
    _assert_diagnostic(
        caplog,
        "credential_encryption_error",
        persistence_state,
        "test-authorization-code",
        "test-only-google-client-secret",
        "gmail-callback-provider-error@example.com",
    )


def test_callback_logs_configuration_decryption_and_database_categories(
    client: TestClient,
    monkeypatch,
    caplog,
) -> None:
    user_id = _create_user(client, "gmail-callback-diagnostics@example.com")
    _install_settings(monkeypatch)

    state_database_state = "private-state-database-state"

    def fail_state_database(*_args, **_kwargs):
        raise SQLAlchemyError()

    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.consume_gmail_oauth_state",
        fail_state_database,
    )
    assert _redirect_result(
        _callback(
            client,
            params={
                "code": "private-diagnostic-code",
                "state": state_database_state,
            },
        )
    ) == "error"
    _assert_diagnostic(
        caplog,
        "state_database_error",
        state_database_state,
        "private-diagnostic-code",
    )

    caplog.clear()
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.consume_gmail_oauth_state",
        consume_gmail_oauth_state,
    )
    configuration_state = "private-oauth-configuration-state"
    _seed_state(client, user_id, configuration_state)

    def fail_oauth_configuration(*_args, **_kwargs):
        raise GmailOAuthConfigurationError("private configuration detail")

    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        fail_oauth_configuration,
    )
    assert _redirect_result(
        _callback(
            client,
            params={
                "code": "private-diagnostic-code",
                "state": configuration_state,
            },
        )
    ) == "error"
    _assert_diagnostic(
        caplog,
        "oauth_configuration_error",
        configuration_state,
        "private-diagnostic-code",
        "private configuration detail",
    )

    caplog.clear()
    decryption_state = "private-credential-decryption-state"
    _seed_state(client, user_id, decryption_state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.exchange_gmail_authorization_code",
        _success_grant,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.upsert_gmail_credential",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            GmailCredentialDecryptionError("private ciphertext detail")
        ),
    )
    assert _redirect_result(
        _callback(
            client,
            params={
                "code": "test-authorization-code",
                "state": decryption_state,
            },
        )
    ) == "error"
    _assert_diagnostic(
        caplog,
        "credential_decryption_error",
        decryption_state,
        "test-authorization-code",
        "private ciphertext detail",
    )

    caplog.clear()
    credential_database_state = "private-credential-database-state"
    _seed_state(client, user_id, credential_database_state)
    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.upsert_gmail_credential",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(SQLAlchemyError()),
    )
    assert _redirect_result(
        _callback(
            client,
            params={
                "code": "test-authorization-code",
                "state": credential_database_state,
            },
        )
    ) == "error"
    _assert_diagnostic(
        caplog,
        "credential_database_error",
        credential_database_state,
        "test-authorization-code",
        "dummy-refresh-token",
        "gmail-callback-diagnostics@example.com",
    )


def test_exchange_uses_official_flow_fixed_scope_and_redirect(
    monkeypatch,
) -> None:
    calls: dict[str, object] = {}
    state = "fixed-callback-state"
    settings = _settings()
    expected_verifier = derive_gmail_pkce_verifier(state, settings)

    class FakeFlow:
        credentials = SimpleNamespace(
            granted_scopes=GMAIL_COMPOSE_SCOPE,
            refresh_token="dummy-refresh-token",
        )

        def __init__(self, code_verifier: str) -> None:
            self.code_verifier = code_verifier

        def fetch_token(self, **kwargs):
            kwargs.setdefault("code_verifier", self.code_verifier)
            calls["token_args"] = kwargs

    def from_client_config(
        client_config,
        *,
        scopes,
        redirect_uri,
        code_verifier,
        autogenerate_code_verifier,
    ):
        calls["client_config"] = client_config
        calls["scopes"] = scopes
        calls["redirect_uri"] = redirect_uri
        calls["flow_code_verifier"] = code_verifier
        calls["autogenerate_code_verifier"] = autogenerate_code_verifier
        return FakeFlow(code_verifier)

    monkeypatch.setattr(
        "app.integrations.gmail.oauth.Flow.from_client_config",
        from_client_config,
    )
    grant = exchange_gmail_authorization_code(
        "fake-code-value",
        state,
        settings,
    )

    assert calls["scopes"] == [GMAIL_COMPOSE_SCOPE]
    assert calls["redirect_uri"] == (
        "http://localhost:8000/api/v1/gmail/oauth/callback"
    )
    assert calls["flow_code_verifier"] == expected_verifier
    assert calls["autogenerate_code_verifier"] is False
    assert calls["token_args"] == {
        "code": "fake-code-value",
        "code_verifier": expected_verifier,
    }
    assert grant.granted_scopes == (GMAIL_COMPOSE_SCOPE,)


def test_exchange_sanitizes_invalid_authorization_code(monkeypatch) -> None:
    class FakeFlow:
        credentials = None

        def fetch_token(self, **kwargs):
            raise RuntimeError("provider response includes private-code-value")

    monkeypatch.setattr(
        "app.integrations.gmail.oauth.Flow.from_client_config",
        lambda *_args, **_kwargs: FakeFlow(),
    )

    try:
        exchange_gmail_authorization_code(
            "private-code-value",
            "private-test-state",
            _settings(),
        )
    except GmailOAuthExchangeError as error:
        assert "private-code-value" not in str(error)
    else:
        raise AssertionError("Provider failure was not sanitized.")

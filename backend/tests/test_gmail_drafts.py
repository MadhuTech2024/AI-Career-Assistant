import base64
import json
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace

from fastapi.testclient import TestClient
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError

from app.core.config import Settings
from app.integrations.gmail.oauth import GMAIL_COMPOSE_SCOPE
from app.models import GmailAccount
from app.services.gmail_credentials import (
    decrypt_refresh_token,
    upsert_gmail_credential,
)

DRAFT_URL = "/api/v1/gmail/drafts"
DRAFT_PAYLOAD = {
    "recipient": "recruiter@example.com",
    "subject": "Software Engineer application",
    "body": "Hello,\n\nI am interested in the role.",
}


def _settings() -> Settings:
    return Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        google_client_id="test-client-id.apps.googleusercontent.com",
        google_client_secret="test-only-google-client-secret",
        gmail_token_encryption_keys=json.dumps(
            {"v1": base64.b64encode(b"g" * 32).decode("ascii")}
        ),
        gmail_token_encryption_active_version="v1",
    )


def _register_and_login(client: TestClient, email: str) -> tuple[int, str]:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Gmail Draft User",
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
    token = login.json()["access_token"]
    profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    return profile.json()["id"], token


def _connect_gmail(client: TestClient, user_id: int) -> None:
    db = client.app.state.test_session_factory()
    try:
        upsert_gmail_credential(
            db,
            user_id,
            "dummy-refresh-token-for-tests",
            [GMAIL_COMPOSE_SCOPE],
            _settings(),
        )
    finally:
        db.close()


def _install_google_mocks(monkeypatch, *, result=None, failure=None):
    calls: dict[str, object] = {"draft_create": [], "messages_send": 0}

    class FakeCredentials:
        def __init__(self, **kwargs):
            calls["credentials"] = kwargs

        def refresh(self, request):
            calls["refresh_request"] = request

    class DraftRequest:
        def __init__(self, **kwargs):
            calls["create_kwargs"] = kwargs

        def execute(self):
            if failure is not None:
                raise failure
            return result if result is not None else {"id": "test-draft-id"}

    class DraftsResource:
        def create(self, **kwargs):
            calls["draft_create"].append(kwargs)
            return DraftRequest(**kwargs)

    class UsersResource:
        def drafts(self):
            return DraftsResource()

        def messages(self):
            class MessagesResource:
                def send(self, **_kwargs):
                    calls["messages_send"] += 1
                    raise AssertionError("Draft endpoint must never send.")

            return MessagesResource()

    monkeypatch.setattr(
        "app.api.v1.endpoints.gmail.get_settings",
        _settings,
    )
    monkeypatch.setattr(
        "app.services.gmail_drafts.Credentials",
        FakeCredentials,
    )
    monkeypatch.setattr(
        "app.services.gmail_drafts.Request",
        lambda: "mock-request-transport",
    )
    monkeypatch.setattr(
        "app.services.gmail_drafts.build",
        lambda *args, **kwargs: (
            calls.update({"build_args": args, "build_kwargs": kwargs})
            or SimpleNamespace(users=lambda: UsersResource())
        ),
    )
    return calls


def test_authenticated_user_creates_encoded_gmail_draft(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id, token = _register_and_login(
        client,
        "gmail-draft-user@example.com",
    )
    _connect_gmail(client, user_id)
    calls = _install_google_mocks(monkeypatch)
    decrypted_users: list[int] = []
    actual_decrypt = decrypt_refresh_token

    def track_decryption(account: GmailAccount, authenticated_user_id: int, settings):
        decrypted_users.append(authenticated_user_id)
        assert account.user_id == authenticated_user_id
        return actual_decrypt(account, authenticated_user_id, settings)

    monkeypatch.setattr(
        "app.services.gmail_drafts.decrypt_refresh_token",
        track_decryption,
    )

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "draft_id": "test-draft-id",
        "message": "Draft created successfully.",
    }
    assert decrypted_users == [user_id]
    assert calls["credentials"]["refresh_token"] == (
        "dummy-refresh-token-for-tests"
    )
    assert calls["credentials"]["scopes"] == [GMAIL_COMPOSE_SCOPE]
    assert calls["build_args"] == ("gmail", "v1")
    assert calls["build_kwargs"]["cache_discovery"] is False
    assert calls["build_kwargs"]["credentials"] is not None
    assert calls["draft_create"] == [
        {
            "userId": "me",
            "body": {
                "message": {
                    "raw": calls["create_kwargs"]["body"]["message"]["raw"]
                }
            },
        }
    ]
    assert calls["messages_send"] == 0

    raw_message = calls["create_kwargs"]["body"]["message"]["raw"]
    decoded = base64.urlsafe_b64decode(raw_message)
    message = BytesParser(policy=policy.default).parsebytes(decoded)
    assert message["To"] == DRAFT_PAYLOAD["recipient"]
    assert message["Subject"] == DRAFT_PAYLOAD["subject"]
    assert message.get_content() == DRAFT_PAYLOAD["body"] + "\n"
    assert "dummy-refresh-token-for-tests" not in response.text


def test_gmail_draft_requires_authentication(client: TestClient) -> None:
    assert client.post(DRAFT_URL, json=DRAFT_PAYLOAD).status_code == 401


def test_disconnected_account_is_rejected_without_google_calls(
    client: TestClient,
    monkeypatch,
) -> None:
    _, token = _register_and_login(client, "gmail-draft-disconnected@example.com")
    calls = _install_google_mocks(monkeypatch)

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "gmail_not_connected"
    assert calls["draft_create"] == []


def test_gmail_credentials_are_decrypted_only_for_authenticated_user(
    client: TestClient,
    monkeypatch,
) -> None:
    owner_id, _ = _register_and_login(client, "gmail-draft-owner@example.com")
    caller_id, token = _register_and_login(
        client,
        "gmail-draft-caller@example.com",
    )
    _connect_gmail(client, owner_id)
    calls = _install_google_mocks(monkeypatch)
    decrypted_users: list[int] = []

    def track_decryption(account: GmailAccount, user_id: int, settings):
        decrypted_users.append(user_id)
        assert account.user_id == user_id
        return "caller-only-dummy-refresh-token"

    monkeypatch.setattr(
        "app.services.gmail_drafts.decrypt_refresh_token",
        track_decryption,
    )

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 409
    assert decrypted_users == []
    assert calls["draft_create"] == []


def test_gmail_draft_rejects_missing_scope(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id, token = _register_and_login(
        client,
        "gmail-draft-missing-scope@example.com",
    )
    _connect_gmail(client, user_id)
    db = client.app.state.test_session_factory()
    try:
        account = db.query(GmailAccount).filter_by(user_id=user_id).one()
        account.granted_scopes = []
        db.commit()
    finally:
        db.close()
    calls = _install_google_mocks(monkeypatch)

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "gmail_scope_missing"
    assert calls["draft_create"] == []


def test_gmail_draft_rejects_user_id_and_header_injection(
    client: TestClient,
) -> None:
    user_id, token = _register_and_login(
        client,
        "gmail-draft-invalid-input@example.com",
    )
    _connect_gmail(client, user_id)

    user_id_response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={**DRAFT_PAYLOAD, "user_id": 9999},
    )
    subject_response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={**DRAFT_PAYLOAD, "subject": "Subject\r\nBcc: other@example.com"},
    )

    assert user_id_response.status_code == 422
    assert subject_response.status_code == 422


def test_revoked_authorization_returns_sanitized_error(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id, token = _register_and_login(
        client,
        "gmail-draft-revoked@example.com",
    )
    _connect_gmail(client, user_id)
    calls = _install_google_mocks(
        monkeypatch,
        failure=RefreshError("private-refresh-token-detail"),
    )

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "gmail_reauthorization_required"
    assert "private-refresh-token-detail" not in response.text
    assert calls["messages_send"] == 0


def test_gmail_api_failure_returns_sanitized_error(
    client: TestClient,
    monkeypatch,
) -> None:
    user_id, token = _register_and_login(
        client,
        "gmail-draft-provider-error@example.com",
    )
    _connect_gmail(client, user_id)
    failure = HttpError(
        SimpleNamespace(status=500, reason="Internal Server Error"),
        b"private-provider-response-token",
    )
    calls = _install_google_mocks(monkeypatch, failure=failure)

    response = client.post(
        DRAFT_URL,
        headers={"Authorization": f"Bearer {token}"},
        json=DRAFT_PAYLOAD,
    )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "gmail_provider_error"
    assert "private-provider-response-token" not in response.text
    assert calls["messages_send"] == 0

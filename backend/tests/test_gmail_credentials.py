import base64
import json

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.integrations.gmail.oauth import GMAIL_COMPOSE_SCOPE
from app.models import GmailAccount
from app.services.gmail_credentials import (
    EncryptedGmailToken,
    GmailCredentialConfigurationError,
    GmailCredentialDecryptionError,
    GmailRefreshTokenRequiredError,
    disconnect_gmail_account,
    decrypt_refresh_token,
    encrypt_refresh_token,
    get_gmail_credential_metadata,
    reencrypt_gmail_credentials,
    upsert_gmail_credential,
)


def _settings(
    *,
    key_version: str = "v1",
    key: bytes = b"a" * 32,
) -> Settings:
    return Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        gmail_token_encryption_keys=json.dumps(
            {key_version: base64.b64encode(key).decode("ascii")}
        ),
        gmail_token_encryption_active_version=key_version,
        _env_file=None,
    )


def _register_user(client: TestClient, email: str) -> int:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Credential Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert response.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    return profile.json()["id"]


def test_refresh_token_encryption_round_trip_and_unique_nonces() -> None:
    settings = _settings()
    first = encrypt_refresh_token("refresh-token-value", 17, settings)
    second = encrypt_refresh_token("refresh-token-value", 17, settings)

    assert first.ciphertext != b"refresh-token-value"
    assert first.nonce != second.nonce
    assert decrypt_refresh_token(first, 17, settings) == "refresh-token-value"


def test_missing_or_invalid_encryption_configuration_fails_safely() -> None:
    missing = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        _env_file=None,
    )
    invalid = _settings(key=b"short")
    malformed = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        gmail_token_encryption_keys="malformed-key-ring-value",
        gmail_token_encryption_active_version="v1",
        _env_file=None,
    )

    for settings in (missing, invalid, malformed):
        try:
            encrypt_refresh_token("refresh-token-value", 1, settings)
        except GmailCredentialConfigurationError as error:
            assert "refresh-token-value" not in str(error)
            assert "short" not in str(error)
        else:
            raise AssertionError("Invalid encryption configuration was accepted.")


def test_unknown_key_version_and_tampered_ciphertext_are_rejected() -> None:
    encrypted = encrypt_refresh_token("refresh-token-value", 5, _settings())
    with_unknown_version = EncryptedGmailToken(
        ciphertext=encrypted.ciphertext,
        nonce=encrypted.nonce,
        key_version="v2",
    )
    try:
        decrypt_refresh_token(with_unknown_version, 5, _settings())
    except GmailCredentialConfigurationError:
        pass
    else:
        raise AssertionError("Unknown key version was accepted.")

    altered_ciphertext = bytes([encrypted.ciphertext[0] ^ 1]) + encrypted.ciphertext[1:]
    tampered = EncryptedGmailToken(
        ciphertext=altered_ciphertext,
        nonce=encrypted.nonce,
        key_version=encrypted.key_version,
    )
    try:
        decrypt_refresh_token(tampered, 5, _settings())
    except GmailCredentialDecryptionError as error:
        assert "refresh-token-value" not in str(error)
    else:
        raise AssertionError("Tampered ciphertext was accepted.")


def test_user_id_is_bound_to_ciphertext_aad() -> None:
    encrypted = encrypt_refresh_token("refresh-token-value", 7, _settings())

    try:
        decrypt_refresh_token(encrypted, 8, _settings())
    except GmailCredentialDecryptionError:
        pass
    else:
        raise AssertionError("Ciphertext decrypted for a different user.")


def test_credentials_are_isolated_and_metadata_never_contains_tokens(
    client: TestClient,
) -> None:
    first_user_id = _register_user(client, "gmail-credential-1@example.com")
    second_user_id = _register_user(client, "gmail-credential-2@example.com")
    settings = _settings()
    db = client.app.state.test_session_factory()
    try:
        first_metadata = upsert_gmail_credential(
            db,
            first_user_id,
            "first-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            settings,
        )
        second_metadata = upsert_gmail_credential(
            db,
            second_user_id,
            "second-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            settings,
        )

        assert first_metadata.id != second_metadata.id
        assert get_gmail_credential_metadata(db, first_user_id) == first_metadata
        assert get_gmail_credential_metadata(db, second_user_id) == second_metadata
        assert "refresh_token" not in first_metadata.__dict__
        assert "first-refresh-token" not in repr(first_metadata)
        first_account = db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == first_user_id)
        )
        assert first_account is not None
        assert b"first-refresh-token" not in first_account.encrypted_refresh_token
        assert decrypt_refresh_token(first_account, first_user_id, settings) == (
            "first-refresh-token"
        )
        try:
            decrypt_refresh_token(first_account, second_user_id, settings)
        except GmailCredentialDecryptionError:
            pass
        else:
            raise AssertionError("A different user decrypted the credential.")
    finally:
        db.close()


def test_key_rotation_reencrypts_and_verifies_all_credentials(
    client: TestClient,
) -> None:
    first_user_id = _register_user(client, "gmail-rotate-1@example.com")
    second_user_id = _register_user(client, "gmail-rotate-2@example.com")
    old_key = b"a" * 32
    new_key = b"b" * 32
    initial_settings = _settings(key_version="v1", key=old_key)
    rotation_settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        gmail_token_encryption_keys=json.dumps({
            "v1": base64.b64encode(old_key).decode("ascii"),
            "v2": base64.b64encode(new_key).decode("ascii"),
        }),
        gmail_token_encryption_active_version="v2",
        _env_file=None,
    )
    db = client.app.state.test_session_factory()
    try:
        upsert_gmail_credential(
            db,
            first_user_id,
            "first-rotation-token",
            [GMAIL_COMPOSE_SCOPE],
            initial_settings,
        )
        upsert_gmail_credential(
            db,
            second_user_id,
            "second-rotation-token",
            [GMAIL_COMPOSE_SCOPE],
            initial_settings,
        )

        assert reencrypt_gmail_credentials(db, rotation_settings) == 2
        for user_id, expected in (
            (first_user_id, "first-rotation-token"),
            (second_user_id, "second-rotation-token"),
        ):
            account = db.scalar(
                select(GmailAccount).where(GmailAccount.user_id == user_id)
            )
            assert account is not None
            assert account.key_version == "v2"
            assert decrypt_refresh_token(
                account,
                user_id,
                rotation_settings,
            ) == expected
    finally:
        db.close()


def test_missing_refresh_token_preserves_valid_encrypted_value(
    client: TestClient,
) -> None:
    user_id = _register_user(client, "gmail-credential-preserve@example.com")
    settings = _settings()
    db = client.app.state.test_session_factory()
    try:
        metadata = upsert_gmail_credential(
            db,
            user_id,
            "existing-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            settings,
        )
        account = db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user_id)
        )
        assert account is not None
        previous = (
            account.encrypted_refresh_token,
            account.nonce,
            account.key_version,
        )

        updated = upsert_gmail_credential(
            db,
            user_id,
            None,
            [GMAIL_COMPOSE_SCOPE],
            settings,
        )

        assert updated.id == metadata.id
        assert (
            account.encrypted_refresh_token,
            account.nonce,
            account.key_version,
        ) == previous
        assert decrypt_refresh_token(account, user_id, settings) == (
            "existing-refresh-token"
        )
    finally:
        db.close()


def test_new_credential_requires_refresh_token(
    client: TestClient,
) -> None:
    user_id = _register_user(client, "gmail-credential-required@example.com")
    db = client.app.state.test_session_factory()
    try:
        try:
            upsert_gmail_credential(
                db,
                user_id,
                None,
                [GMAIL_COMPOSE_SCOPE],
                _settings(),
            )
        except GmailRefreshTokenRequiredError:
            pass
        else:
            raise AssertionError("A tokenless credential was created.")
    finally:
        db.close()


def test_credential_deletion_removes_only_the_selected_user(
    client: TestClient,
) -> None:
    first_user_id = _register_user(client, "gmail-credential-delete-1@example.com")
    second_user_id = _register_user(client, "gmail-credential-delete-2@example.com")
    db = client.app.state.test_session_factory()
    try:
        upsert_gmail_credential(
            db,
            first_user_id,
            "first-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            _settings(),
        )
        upsert_gmail_credential(
            db,
            second_user_id,
            "second-refresh-token",
            [GMAIL_COMPOSE_SCOPE],
            _settings(),
        )

        assert disconnect_gmail_account(db, first_user_id)
        assert get_gmail_credential_metadata(db, first_user_id) is None
        assert get_gmail_credential_metadata(db, second_user_id) is not None
        assert not disconnect_gmail_account(db, first_user_id)
    finally:
        db.close()

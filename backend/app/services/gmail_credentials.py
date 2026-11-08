import base64
from dataclasses import dataclass
from datetime import datetime
import hmac
import json
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations.gmail.oauth import GMAIL_COMPOSE_SCOPE
from app.models import GmailAccount

GMAIL_TOKEN_NONCE_BYTES = 12
GMAIL_TOKEN_KEY_BYTES = 32
_KEY_VERSION_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
_AAD_PURPOSE = b"ai-career-assistant:gmail:refresh-token:user:"


class GmailCredentialConfigurationError(Exception):
    """Raised when Gmail token encryption is not configured safely."""


class GmailCredentialDecryptionError(Exception):
    """Raised when an encrypted Gmail credential cannot be authenticated."""


class GmailRefreshTokenRequiredError(Exception):
    """Raised when a new Gmail connection has no refresh token to store."""


class GmailScopesInvalidError(Exception):
    """Raised when granted scopes exceed the supported Gmail scope."""


@dataclass(frozen=True)
class EncryptedGmailToken:
    ciphertext: bytes
    nonce: bytes
    key_version: str


@dataclass(frozen=True)
class GmailCredentialMetadata:
    id: int
    granted_scopes: tuple[str, ...]
    connected_at: datetime
    updated_at: datetime


def _settings_or_default(settings: Settings | None) -> Settings:
    return settings if settings is not None else get_settings()


def _key_for_version(settings: Settings, version: str) -> bytes:
    if not _KEY_VERSION_PATTERN.fullmatch(version):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        )
    key_ring = settings.gmail_token_encryption_keys
    if key_ring is None:
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured."
        )
    try:
        parsed_ring = json.loads(key_ring.get_secret_value())
    except (TypeError, ValueError):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        ) from None
    if not isinstance(parsed_ring, dict):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        )
    configured = parsed_ring.get(version)
    if configured is None:
        raise GmailCredentialConfigurationError(
            "The Gmail token encryption key version is unavailable."
        )
    if not isinstance(configured, str):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        )
    try:
        key = base64.b64decode(configured, validate=True)
    except (TypeError, ValueError):
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        ) from None
    if len(key) != GMAIL_TOKEN_KEY_BYTES:
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured correctly."
        )
    return key


def _active_key(settings: Settings) -> tuple[str, bytes]:
    version = settings.gmail_token_encryption_active_version
    if version is None:
        raise GmailCredentialConfigurationError(
            "Gmail token encryption is not configured."
        )
    return version, _key_for_version(settings, version)


def _aad(user_id: int) -> bytes:
    if user_id < 1:
        raise GmailCredentialDecryptionError(
            "The Gmail credential could not be decrypted."
        )
    return _AAD_PURPOSE + str(user_id).encode("ascii")


def encrypt_refresh_token(
    refresh_token: str,
    user_id: int,
    settings: Settings | None = None,
) -> EncryptedGmailToken:
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise GmailRefreshTokenRequiredError(
            "A Gmail refresh token is required."
        )
    active_settings = _settings_or_default(settings)
    version, key = _active_key(active_settings)
    nonce = secrets.token_bytes(GMAIL_TOKEN_NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(
        nonce,
        refresh_token.encode("utf-8"),
        _aad(user_id),
    )
    return EncryptedGmailToken(
        ciphertext=ciphertext,
        nonce=nonce,
        key_version=version,
    )


def decrypt_refresh_token(
    encrypted: GmailAccount | EncryptedGmailToken,
    user_id: int,
    settings: Settings | None = None,
) -> str:
    active_settings = _settings_or_default(settings)
    if isinstance(encrypted, GmailAccount):
        ciphertext = encrypted.encrypted_refresh_token
        nonce = encrypted.nonce
        version = encrypted.key_version
    else:
        ciphertext = encrypted.ciphertext
        nonce = encrypted.nonce
        version = encrypted.key_version

    if (
        not isinstance(ciphertext, bytes)
        or len(ciphertext) < 16
        or not isinstance(nonce, bytes)
        or len(nonce) != GMAIL_TOKEN_NONCE_BYTES
    ):
        raise GmailCredentialDecryptionError(
            "The Gmail credential could not be decrypted."
        )
    key = _key_for_version(active_settings, version)
    try:
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _aad(user_id),
        )
        return plaintext.decode("utf-8")
    except (InvalidTag, UnicodeDecodeError, ValueError):
        raise GmailCredentialDecryptionError(
            "The Gmail credential could not be decrypted."
        ) from None


def _validated_scopes(scopes: list[str] | tuple[str, ...]) -> list[str]:
    if any(not isinstance(scope, str) for scope in scopes):
        raise GmailScopesInvalidError(
            "Only the Gmail compose scope can be stored."
        )
    normalized = sorted(set(scopes))
    if normalized != [GMAIL_COMPOSE_SCOPE]:
        raise GmailScopesInvalidError(
            "Only the Gmail compose scope can be stored."
        )
    return normalized


def _metadata(account: GmailAccount) -> GmailCredentialMetadata:
    return GmailCredentialMetadata(
        id=account.id,
        granted_scopes=tuple(account.granted_scopes),
        connected_at=account.connected_at,
        updated_at=account.updated_at,
    )


def upsert_gmail_credential(
    db: Session,
    user_id: int,
    refresh_token: str | None,
    granted_scopes: list[str] | tuple[str, ...],
    settings: Settings | None = None,
) -> GmailCredentialMetadata:
    scopes = _validated_scopes(granted_scopes)
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == user_id)
    )

    if refresh_token is None:
        if account is None:
            raise GmailRefreshTokenRequiredError(
                "Google did not provide a refresh token for this Gmail account."
            )
        decrypt_refresh_token(account, user_id, settings)
        account.granted_scopes = scopes
    else:
        encrypted = encrypt_refresh_token(refresh_token, user_id, settings)
        if account is None:
            account = GmailAccount(
                user_id=user_id,
                encrypted_refresh_token=encrypted.ciphertext,
                nonce=encrypted.nonce,
                key_version=encrypted.key_version,
                granted_scopes=scopes,
            )
            db.add(account)
        else:
            account.encrypted_refresh_token = encrypted.ciphertext
            account.nonce = encrypted.nonce
            account.key_version = encrypted.key_version
            account.granted_scopes = scopes

    try:
        db.flush()
        db.refresh(account)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _metadata(account)


def get_gmail_credential_metadata(
    db: Session,
    user_id: int,
) -> GmailCredentialMetadata | None:
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == user_id)
    )
    return _metadata(account) if account is not None else None


def disconnect_gmail_account(db: Session, user_id: int) -> bool:
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == user_id)
    )
    if account is None:
        return False
    db.delete(account)
    db.commit()
    return True


def reencrypt_gmail_credentials(
    db: Session,
    settings: Settings,
) -> int:
    _active_key(settings)
    accounts = list(
        db.scalars(
            select(GmailAccount)
            .order_by(GmailAccount.id)
            .with_for_update()
        )
    )
    try:
        for account in accounts:
            refresh_token = decrypt_refresh_token(
                account,
                account.user_id,
                settings,
            )
            encrypted = encrypt_refresh_token(
                refresh_token,
                account.user_id,
                settings,
            )
            verified = decrypt_refresh_token(
                encrypted,
                account.user_id,
                settings,
            )
            if not hmac.compare_digest(
                refresh_token.encode("utf-8"),
                verified.encode("utf-8"),
            ):
                raise GmailCredentialDecryptionError(
                    "The Gmail credential could not be verified after rotation."
                )
            account.encrypted_refresh_token = encrypted.ciphertext
            account.nonce = encrypted.nonce
            account.key_version = encrypted.key_version
        db.commit()
    except Exception:
        db.rollback()
        raise
    return len(accounts)

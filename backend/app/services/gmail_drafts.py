import base64
from email.message import EmailMessage

from httplib2.error import HttpLib2Error
from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations.gmail.oauth import (
    GMAIL_COMPOSE_SCOPE,
    GOOGLE_TOKEN_ENDPOINT,
)
from app.models import GmailAccount
from app.schemas.gmail import GmailDraftRequest
from app.services.gmail_credentials import (
    GmailCredentialConfigurationError,
    GmailCredentialDecryptionError,
    decrypt_refresh_token,
)


class GmailDraftError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


class GmailDraftNotConnectedError(GmailDraftError):
    def __init__(self) -> None:
        super().__init__(
            409,
            "gmail_not_connected",
            "Connect a Gmail account before creating a draft.",
        )


class GmailDraftScopeError(GmailDraftError):
    def __init__(self) -> None:
        super().__init__(
            403,
            "gmail_scope_missing",
            "The connected Gmail account is missing the required permission.",
        )


class GmailDraftConfigurationError(GmailDraftError):
    def __init__(self) -> None:
        super().__init__(
            503,
            "gmail_unavailable",
            "Gmail draft creation is not configured correctly.",
        )


class GmailDraftAuthorizationError(GmailDraftError):
    def __init__(self) -> None:
        super().__init__(
            401,
            "gmail_reauthorization_required",
            "Gmail authorization is no longer valid. Reconnect your account.",
        )


class GmailDraftProviderError(GmailDraftError):
    def __init__(self) -> None:
        super().__init__(
            502,
            "gmail_provider_error",
            "Gmail could not create the draft. Try again later.",
        )


def _client_credentials(settings: Settings) -> tuple[str, str]:
    client_id = settings.google_client_id
    client_secret = settings.google_client_secret
    if (
        not client_id
        or not client_id.strip()
        or client_secret is None
        or not client_secret.get_secret_value()
    ):
        raise GmailDraftConfigurationError()
    return client_id, client_secret.get_secret_value()


def _encoded_message(payload: GmailDraftRequest) -> str:
    message = EmailMessage()
    message["To"] = str(payload.recipient)
    message["Subject"] = payload.subject
    message.set_content(payload.body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")


def create_gmail_draft(
    db: Session,
    user_id: int,
    payload: GmailDraftRequest,
    settings: Settings | None = None,
) -> str:
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == user_id)
    )
    if account is None:
        raise GmailDraftNotConnectedError()
    if set(account.granted_scopes) != {GMAIL_COMPOSE_SCOPE}:
        raise GmailDraftScopeError()

    active_settings = settings or get_settings()
    client_id, client_secret = _client_credentials(active_settings)
    try:
        refresh_token = decrypt_refresh_token(
            account,
            user_id,
            active_settings,
        )
    except GmailCredentialConfigurationError:
        raise GmailDraftConfigurationError() from None
    except GmailCredentialDecryptionError:
        raise GmailDraftAuthorizationError() from None

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=GOOGLE_TOKEN_ENDPOINT,
        client_id=client_id,
        client_secret=client_secret,
        scopes=[GMAIL_COMPOSE_SCOPE],
    )
    try:
        credentials.refresh(Request())
        gmail = build(
            "gmail",
            "v1",
            credentials=credentials,
            cache_discovery=False,
        )
        result = (
            gmail.users()
            .drafts()
            .create(
                userId="me",
                body={"message": {"raw": _encoded_message(payload)}},
            )
            .execute()
        )
    except RefreshError:
        raise GmailDraftAuthorizationError() from None
    except HttpError as exc:
        if getattr(exc.resp, "status", None) in {401, 403}:
            raise GmailDraftAuthorizationError() from None
        raise GmailDraftProviderError() from None
    except (GoogleAuthError, HttpLib2Error, OSError):
        raise GmailDraftProviderError() from None

    draft_id = result.get("id") if isinstance(result, dict) else None
    if not isinstance(draft_id, str) or not draft_id:
        raise GmailDraftProviderError()
    return draft_id

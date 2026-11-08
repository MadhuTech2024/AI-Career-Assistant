from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
import hashlib
import hmac
import secrets
from base64 import urlsafe_b64encode
from urllib.parse import urlsplit

from google_auth_oauthlib.flow import Flow
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import GmailOAuthState

GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
OAUTH_STATE_TTL = timedelta(minutes=10)
GOOGLE_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GMAIL_OAUTH_PKCE_PURPOSE = b"ai-career-assistant:gmail-oauth:pkce-verifier:v1:"


class GmailOAuthConfigurationError(Exception):
    """Raised when Google OAuth configuration is incomplete or invalid."""


class GmailOAuthExchangeError(Exception):
    """Raised when the authorization code cannot be exchanged safely."""


class GmailOAuthScopeError(Exception):
    """Raised when Google did not grant exactly the requested Gmail scope."""


@dataclass(frozen=True)
class GmailOAuthGrant:
    refresh_token: str | None
    granted_scopes: tuple[str, ...]


def derive_gmail_pkce_verifier(state: str, settings: Settings) -> str:
    if not isinstance(state, str) or not state:
        raise GmailOAuthConfigurationError(
            "Gmail OAuth PKCE is not configured correctly."
        )
    secret = settings.gmail_oauth_pkce_secret
    if secret is None:
        raise GmailOAuthConfigurationError(
            "Gmail OAuth PKCE is not configured."
        )
    digest = hmac.new(
        secret.get_secret_value().encode("utf-8"),
        GMAIL_OAUTH_PKCE_PURPOSE + state.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    verifier = urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    if not 43 <= len(verifier) <= 128:
        raise GmailOAuthConfigurationError(
            "Gmail OAuth PKCE verifier is invalid."
        )
    return verifier


def _oauth_config(settings: Settings) -> tuple[str, str, str]:
    client_id = settings.google_client_id
    client_secret = settings.google_client_secret
    redirect_uri = settings.google_redirect_uri
    if (
        not client_id
        or not client_id.strip()
        or client_secret is None
        or not client_secret.get_secret_value()
        or not redirect_uri
    ):
        raise GmailOAuthConfigurationError(
            "Gmail OAuth is not configured on the server."
        )
    parsed = urlsplit(redirect_uri)
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or redirect_uri != redirect_uri.strip()
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme == "http"
            and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        )
    ):
        raise GmailOAuthConfigurationError(
            "The configured Gmail OAuth redirect URI is invalid."
        )
    return client_id, client_secret.get_secret_value(), redirect_uri


def exchange_gmail_authorization_code(
    code: str,
    state: str,
    settings: Settings,
) -> GmailOAuthGrant:
    if not code or len(code) > 4096:
        raise GmailOAuthExchangeError(
            "The Gmail authorization could not be completed."
        )
    client_id, client_secret, redirect_uri = _oauth_config(settings)
    code_verifier = derive_gmail_pkce_verifier(state, settings)
    try:
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": GOOGLE_AUTHORIZATION_ENDPOINT,
                    "token_uri": GOOGLE_TOKEN_ENDPOINT,
                    "redirect_uris": [redirect_uri],
                }
            },
            scopes=[GMAIL_COMPOSE_SCOPE],
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            autogenerate_code_verifier=False,
        )
        flow.fetch_token(code=code)
        credentials = flow.credentials
        granted_scopes = credentials.granted_scopes
        if isinstance(granted_scopes, str):
            scope_values = granted_scopes.split()
        elif isinstance(granted_scopes, (list, tuple, set)):
            scope_values = list(granted_scopes)
        else:
            raise GmailOAuthScopeError(
                "Google did not grant the required Gmail permission."
            )
        if any(not isinstance(scope, str) for scope in scope_values):
            raise GmailOAuthScopeError(
                "Google did not grant the required Gmail permission."
            )
        normalized_scopes = tuple(sorted(set(scope_values)))
        if normalized_scopes != (GMAIL_COMPOSE_SCOPE,):
            raise GmailOAuthScopeError(
                "Google did not grant the required Gmail permission."
            )
        refresh_token = credentials.refresh_token
        if refresh_token is not None and not isinstance(refresh_token, str):
            raise GmailOAuthExchangeError(
                "The Gmail authorization could not be completed."
            )
        return GmailOAuthGrant(
            refresh_token=refresh_token,
            granted_scopes=normalized_scopes,
        )
    except GmailOAuthScopeError:
        raise
    except Exception:
        raise GmailOAuthExchangeError(
            "The Gmail authorization could not be completed."
        ) from None


def create_gmail_authorization_url(
    db: Session,
    user_id: int,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> str:
    client_id, client_secret, redirect_uri = _oauth_config(settings)
    issued_at = now or datetime.now(timezone.utc)
    state = secrets.token_urlsafe(32)
    code_verifier = derive_gmail_pkce_verifier(state, settings)
    state_hash = hashlib.sha256(state.encode("ascii")).hexdigest()

    db.add(
        GmailOAuthState(
            user_id=user_id,
            state_hash=state_hash,
            created_at=issued_at,
            expires_at=issued_at + OAUTH_STATE_TTL,
        )
    )

    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": GOOGLE_AUTHORIZATION_ENDPOINT,
                "token_uri": GOOGLE_TOKEN_ENDPOINT,
                "redirect_uris": [redirect_uri],
            }
        },
        scopes=[GMAIL_COMPOSE_SCOPE],
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
        autogenerate_code_verifier=False,
    )
    authorization_url, returned_state = flow.authorization_url(
        state=state,
        access_type="offline",
        prompt="consent",
    )
    if returned_state != state:
        raise GmailOAuthConfigurationError(
            "The Gmail OAuth authorization URL could not be created."
        )
    db.commit()
    return authorization_url


def consume_gmail_oauth_state(
    db: Session,
    state: str,
    *,
    now: datetime | None = None,
) -> int | None:
    consumed_at = now or datetime.now(timezone.utc)
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    result = db.execute(
        update(GmailOAuthState)
        .where(
            GmailOAuthState.state_hash == state_hash,
            GmailOAuthState.expires_at > consumed_at,
            GmailOAuthState.consumed_at.is_(None),
        )
        .values(consumed_at=consumed_at)
        .execution_options(synchronize_session=False)
        .returning(GmailOAuthState.user_id)
    )
    user_id = result.scalar_one_or_none()
    if user_id is not None:
        db.commit()
    else:
        db.rollback()
    return user_id

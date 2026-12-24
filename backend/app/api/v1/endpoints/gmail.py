import logging
from typing import Annotated
from urllib.parse import urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.integrations.gmail.oauth import (
    GmailOAuthConfigurationError,
    GmailOAuthExchangeError,
    GmailOAuthScopeError,
    create_gmail_authorization_url,
    consume_gmail_oauth_state,
    exchange_gmail_authorization_code,
)
from app.models import GmailAccount, User
from app.schemas.gmail import (
    GmailDraftRequest,
    GmailDraftResponse,
    GmailOAuthStartResponse,
    GmailStatusResponse,
)
from app.services.gmail_credentials import (
    GmailCredentialConfigurationError,
    GmailCredentialDecryptionError,
    GmailRefreshTokenRequiredError,
    GmailScopesInvalidError,
    disconnect_gmail_account,
    upsert_gmail_credential,
)
from app.services.gmail_drafts import GmailDraftError, create_gmail_draft

router = APIRouter(prefix="/gmail", tags=["gmail"])
logger = logging.getLogger(__name__)
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


def _log_oauth_callback_failure(category: str) -> None:
    logger.warning(
        "Gmail OAuth callback failed: %s",
        category,
        extra={"diagnostic_category": category},
    )


@router.get("/status", response_model=GmailStatusResponse)
def read_gmail_status(
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> GmailStatusResponse:
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == user.id)
    )
    if account is None:
        return GmailStatusResponse(connected=False)
    return GmailStatusResponse(
        connected=True,
        email=None,
        connected_at=account.connected_at,
    )


@router.delete("/account")
def disconnect_gmail(
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> dict[str, object]:
    disconnected = disconnect_gmail_account(db, user.id)
    return {
        "success": True,
        "disconnected": disconnected,
    }


@router.post("/drafts", response_model=GmailDraftResponse)
def create_draft(
    payload: GmailDraftRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> GmailDraftResponse:
    try:
        draft_id = create_gmail_draft(db, user.id, payload, get_settings())
    except GmailDraftError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return GmailDraftResponse(draft_id=draft_id)


@router.get("/oauth/start", response_model=GmailOAuthStartResponse)
def start_gmail_oauth(
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> GmailOAuthStartResponse:
    try:
        authorization_url = create_gmail_authorization_url(
            db,
            user.id,
            get_settings(),
        )
    except GmailOAuthConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "gmail_oauth_not_configured",
                "message": str(exc),
            },
        ) from exc
    return GmailOAuthStartResponse(authorization_url=authorization_url)


def _frontend_result_url(
    result: str,
    settings: Settings | None = None,
) -> str:
    active_settings = settings or get_settings()
    configured_url = active_settings.gmail_frontend_return_url
    if configured_url is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "gmail_oauth_not_configured",
                "message": "Gmail OAuth is not configured on the server.",
            },
        )
    parsed = urlsplit(configured_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "gmail_oauth_not_configured",
                "message": "Gmail OAuth is not configured on the server.",
            },
        )
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode({"gmail_oauth": result}),
            "",
        )
    )


def _oauth_redirect(
    result: str,
    settings: Settings | None = None,
) -> RedirectResponse:
    return RedirectResponse(
        _frontend_result_url(result, settings),
        status_code=303,
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/oauth/callback", include_in_schema=False)
def gmail_oauth_callback(
    db: DatabaseSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    settings = get_settings()
    failure_redirect = _oauth_redirect("error", settings)
    success_redirect = _oauth_redirect("connected", settings)
    if state is None or not state or len(state) > 512:
        _log_oauth_callback_failure("state_invalid")
        return failure_redirect

    try:
        user_id = consume_gmail_oauth_state(db, state)
    except SQLAlchemyError:
        db.rollback()
        _log_oauth_callback_failure("state_database_error")
        return failure_redirect
    if user_id is None:
        _log_oauth_callback_failure("state_invalid")
        return failure_redirect

    if error is not None:
        _log_oauth_callback_failure("provider_denied")
        return failure_redirect
    if code is None or not code.strip():
        _log_oauth_callback_failure("authorization_code_missing")
        return failure_redirect

    try:
        grant = exchange_gmail_authorization_code(code, state, settings)
    except GmailOAuthConfigurationError:
        db.rollback()
        _log_oauth_callback_failure("oauth_configuration_error")
        return failure_redirect
    except GmailOAuthScopeError:
        db.rollback()
        _log_oauth_callback_failure("scope_validation_error")
        return failure_redirect
    except GmailOAuthExchangeError:
        db.rollback()
        _log_oauth_callback_failure("oauth_exchange_error")
        return failure_redirect

    try:
        upsert_gmail_credential(
            db,
            user_id,
            grant.refresh_token,
            grant.granted_scopes,
            settings,
        )
    except GmailCredentialConfigurationError:
        db.rollback()
        _log_oauth_callback_failure("credential_encryption_error")
        return failure_redirect
    except GmailCredentialDecryptionError:
        db.rollback()
        _log_oauth_callback_failure("credential_decryption_error")
        return failure_redirect
    except GmailRefreshTokenRequiredError:
        db.rollback()
        _log_oauth_callback_failure("refresh_token_missing")
        return failure_redirect
    except GmailScopesInvalidError:
        db.rollback()
        _log_oauth_callback_failure("scope_validation_error")
        return failure_redirect
    except SQLAlchemyError:
        db.rollback()
        _log_oauth_callback_failure("credential_database_error")
        return failure_redirect

    return success_redirect

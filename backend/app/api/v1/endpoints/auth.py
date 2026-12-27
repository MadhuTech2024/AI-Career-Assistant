from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    generate_refresh_token,
    hash_refresh_token,
    hash_password,
)
from app.database.session import get_db
from app.models import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    PasswordResetResponse,
    TokenResponse,
    UserProfileResponse,
)
from app.models import AuthSession, PasswordResetToken
from app.schemas.responses import ErrorResponse
from app.services.auth import (
    DuplicateEmailError,
    authenticate_user,
    login_is_limited,
    record_login_failure,
    record_registration_attempt,
    password_reset_attempt_is_limited,
    password_reset_request_is_limited,
    record_password_reset_attempt,
    record_password_reset_request,
    register_user,
    registration_is_limited,
)
from app.services.password_reset import get_password_reset_email_provider

router = APIRouter(prefix="/auth", tags=["authentication"])
logger = logging.getLogger(__name__)
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def _set_session_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    settings,
) -> None:
    secure = bool(settings.cookie_secure)
    samesite = settings.cookie_samesite
    response.set_cookie(
        ACCESS_COOKIE,
        access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.jwt_access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        httponly=False,
        secure=secure,
        samesite=samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/",
    )


def _clear_session_cookies(response: Response, settings) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, settings.csrf_cookie_name):
        path = "/api/v1/auth" if name == REFRESH_COOKIE else "/"
        response.delete_cookie(name, path=path)


def _csrf_valid(request: Request, settings) -> bool:
    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get(settings.csrf_header_name)
    return bool(cookie and header and cookie == header)


def _create_auth_session(
    db: Session,
    user: User,
    settings,
    *,
    commit: bool = True,
) -> tuple[str, str, str]:
    refresh_token = generate_refresh_token()
    csrf_token = generate_csrf_token()
    expires = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)
    db.add(AuthSession(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=expires,
    ))
    if commit:
        db.commit()
    else:
        db.flush()
    return refresh_token, csrf_token, expires.isoformat()


@router.post(
    "/register",
    response_model=UserProfileResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def register(
    request: RegisterRequest,
    db: DatabaseSession,
    http_request: Request,
) -> User:
    if registration_is_limited(db, http_request):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "too_many_requests", "message": "Too many registration attempts. Please try again later."},
        )
    record_registration_attempt(db, http_request)
    try:
        user = register_user(db, request)
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "registration_database_unavailable",
                "message": "Registration is temporarily unavailable. Please try again later.",
            },
        ) from exc
    return user


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={401: {"model": ErrorResponse}},
)
def login(
    request: LoginRequest,
    db: DatabaseSession,
    http_request: Request,
    response: Response,
) -> TokenResponse:
    if login_is_limited(db, http_request, str(request.email)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "too_many_requests", "message": "Too many sign-in attempts. Please try again later."},
        )
    user = authenticate_user(
        db,
        str(request.email),
        request.password.get_secret_value(),
    )
    if user is None:
        record_login_failure(db, http_request, str(request.email))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    refresh_token, csrf_token, _ = _create_auth_session(db, user, settings)
    access_token = create_access_token(user.id, settings)
    _set_session_cookies(
        response,
        access_token,
        refresh_token,
        csrf_token,
        settings,
    )
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: DatabaseSession,
) -> TokenResponse:
    settings = get_settings()
    if not _csrf_valid(request, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_validation_failed", "message": "CSRF validation failed."},
        )
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session is missing.",
        )
    token_hash = hash_refresh_token(refresh_token)
    session = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_hash).with_for_update()
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session is invalid.",
        )
    now = datetime.now(UTC)
    if session.revoked_at is not None:
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == session.user_id)
            .values(revoked_at=now, reuse_detected=True)
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session reuse was detected.",
        )
    started = session.expires_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    if started <= now:
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session has expired.",
        )

    session.revoked_at = now
    new_refresh, csrf_token, _ = _create_auth_session(
        db,
        session.user,
        settings,
        commit=False,
    )
    session.replaced_by_hash = hash_refresh_token(new_refresh)
    db.commit()
    access_token = create_access_token(session.user_id, settings)
    _set_session_cookies(
        response,
        access_token,
        new_refresh,
        csrf_token,
        settings,
    )
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: DatabaseSession,
    _user: AuthenticatedUser,
) -> dict[str, bool]:
    settings = get_settings()
    if not _csrf_valid(request, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_validation_failed", "message": "CSRF validation failed."},
        )
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if refresh_token:
        token_hash = hash_refresh_token(refresh_token)
        session = db.scalar(
            select(AuthSession).where(AuthSession.token_hash == token_hash)
        )
        if session is not None:
            session.revoked_at = datetime.now(UTC)
            db.commit()
    _clear_session_cookies(response, settings)
    return {"logged_out": True}


@router.post("/forgot-password", response_model=PasswordResetResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: DatabaseSession,
    http_request: Request,
) -> PasswordResetResponse:
    if password_reset_request_is_limited(db, http_request):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "too_many_password_reset_requests",
                "message": "Too many password-reset requests. Please try again later.",
            },
        )
    record_password_reset_request(db, http_request)
    user = db.scalar(
        select(User).where(func.lower(User.email) == str(payload.email).strip().lower())
    )
    if user is not None:
        raw_token = token_urlsafe(32)
        token_hash = sha256(raw_token.encode("utf-8")).hexdigest()
        db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
        db.add(PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        db.commit()
        settings = get_settings()
        provider = get_password_reset_email_provider(settings)
        delivery = provider.deliver(
            recipient=str(user.email),
            reset_token=raw_token,
            settings=settings,
        )
        log_delivery = logger.info if delivery.accepted else logger.warning
        error_category = (
            (delivery.error_category or delivery.status)
            if not delivery.accepted
            else "none"
        )
        log_delivery(
            "password_reset_email_delivery provider=%s operation=%s "
            "success=%s error_category=%s",
            delivery.provider,
            "send_password_reset_email",
            delivery.accepted,
            error_category,
            extra={
                "provider": delivery.provider,
                "operation": "send_password_reset_email",
                "success": delivery.accepted,
                "error_category": error_category,
            },
        )
    return PasswordResetResponse(
        message=(
            "If an account exists for that email and email delivery is available, "
            "password reset instructions will be sent."
        )
    )


@router.post("/reset-password", response_model=PasswordResetResponse)
def reset_password(
    payload: ResetPasswordRequest,
    db: DatabaseSession,
    http_request: Request,
) -> PasswordResetResponse:
    if password_reset_attempt_is_limited(db, http_request):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "too_many_password_reset_attempts",
                "message": "Too many password-reset attempts. Please try again later.",
            },
        )
    record_password_reset_attempt(db, http_request)
    token_hash = sha256(payload.token.encode("utf-8")).hexdigest()
    reset = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if reset is None or reset.used_at is not None:
        raise HTTPException(status_code=400, detail={"code": "invalid_reset_token", "message": "The password reset token is invalid or has already been used."})
    expires = reset.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= now:
        raise HTTPException(status_code=400, detail={"code": "expired_reset_token", "message": "The password reset token has expired."})
    user = db.get(User, reset.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail={"code": "invalid_reset_token", "message": "The password reset token is invalid."})
    user.hashed_password = hash_password(payload.password.get_secret_value())
    reset.used_at = now
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id)
        .where(AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    return PasswordResetResponse(message="Your password has been reset. Sign in again.")


@router.get(
    "/me",
    response_model=UserProfileResponse,
    responses={401: {"model": ErrorResponse}},
)
def read_current_user(user: AuthenticatedUser) -> User:
    return user

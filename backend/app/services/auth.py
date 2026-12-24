from datetime import datetime, timedelta, timezone
from hashlib import sha256
import logging

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import AuthRateLimit, User
from app.schemas.auth import RegisterRequest

logger = logging.getLogger(__name__)


class DuplicateEmailError(Exception):
    pass


LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_ACCOUNT_LIMIT = 5
LOGIN_SOURCE_LIMIT = 20
REGISTRATION_WINDOW = timedelta(minutes=15)
REGISTRATION_SOURCE_LIMIT = 10
RESET_REQUEST_WINDOW = timedelta(minutes=15)
RESET_REQUEST_SOURCE_LIMIT = 5
RESET_ATTEMPT_WINDOW = timedelta(minutes=15)
RESET_ATTEMPT_SOURCE_LIMIT = 10


def _source_key(request: Request) -> str:
    address = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        address = forwarded.split(",", 1)[0].strip() or address
    digest = sha256(address.encode("utf-8")).hexdigest()
    return f"source:{digest}"


def _limit_status(
    db: Session,
    key: str,
    limit: int,
    window: timedelta,
) -> bool:
    now = datetime.now(timezone.utc)
    record = db.scalar(
        select(AuthRateLimit).where(AuthRateLimit.key == key)
    )
    if record is None:
        record = AuthRateLimit(
            key=key,
            window_count=0,
            window_started_at=now,
        )
        db.add(record)
        db.commit()
    else:
        started_at = record.window_started_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if now - started_at > window:
            record.window_count = 0
            record.window_started_at = now
            db.commit()
    return record.window_count >= limit


def _record_attempt(
    db: Session,
    key: str,
    window: timedelta,
) -> None:
    now = datetime.now(timezone.utc)
    record = db.scalar(
        select(AuthRateLimit).where(AuthRateLimit.key == key)
    )
    if record is None:
        record = AuthRateLimit(
            key=key,
            window_count=1,
            window_started_at=now,
        )
        db.add(record)
    else:
        started_at = record.window_started_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if now - started_at > window:
            record.window_count = 1
            record.window_started_at = now
        else:
            record.window_count += 1
    db.commit()


def login_is_limited(db: Session, request: Request, email: str) -> bool:
    normalized = normalize_email(email)
    account_key = f"login:account:{sha256(normalized.encode()).hexdigest()}"
    source_key = f"login:{_source_key(request)}"
    return (
        _limit_status(db, account_key, LOGIN_ACCOUNT_LIMIT, LOGIN_WINDOW)
        or _limit_status(db, source_key, LOGIN_SOURCE_LIMIT, LOGIN_WINDOW)
    )


def record_login_failure(db: Session, request: Request, email: str) -> None:
    normalized = normalize_email(email)
    account_key = f"login:account:{sha256(normalized.encode()).hexdigest()}"
    source_key = f"login:{_source_key(request)}"
    _record_attempt(db, account_key, LOGIN_WINDOW)
    _record_attempt(db, source_key, LOGIN_WINDOW)


def registration_is_limited(db: Session, request: Request) -> bool:
    key = f"registration:{_source_key(request)}"
    return _limit_status(db, key, REGISTRATION_SOURCE_LIMIT, REGISTRATION_WINDOW)


def record_registration_attempt(db: Session, request: Request) -> None:
    key = f"registration:{_source_key(request)}"
    _record_attempt(db, key, REGISTRATION_WINDOW)


def password_reset_request_is_limited(db: Session, request: Request) -> bool:
    key = f"password-reset-request:{_source_key(request)}"
    return _limit_status(
        db,
        key,
        RESET_REQUEST_SOURCE_LIMIT,
        RESET_REQUEST_WINDOW,
    )


def record_password_reset_request(db: Session, request: Request) -> None:
    key = f"password-reset-request:{_source_key(request)}"
    _record_attempt(db, key, RESET_REQUEST_WINDOW)


def password_reset_attempt_is_limited(db: Session, request: Request) -> bool:
    key = f"password-reset-attempt:{_source_key(request)}"
    return _limit_status(
        db,
        key,
        RESET_ATTEMPT_SOURCE_LIMIT,
        RESET_ATTEMPT_WINDOW,
    )


def record_password_reset_attempt(db: Session, request: Request) -> None:
    key = f"password-reset-attempt:{_source_key(request)}"
    _record_attempt(db, key, RESET_ATTEMPT_WINDOW)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def register_user(db: Session, request: RegisterRequest) -> User:
    email = normalize_email(str(request.email))
    existing_user = db.scalar(
        select(User).where(func.lower(User.email) == email)
    )
    if existing_user is not None:
        raise DuplicateEmailError

    user = User(
        full_name=request.full_name,
        email=email,
        hashed_password=hash_password(request.password.get_secret_value()),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing_user = db.scalar(
            select(User).where(func.lower(User.email) == email)
        )
        if existing_user is not None:
            raise DuplicateEmailError from exc
        raise

    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    email: str,
    password: str,
) -> User | None:
    normalized_email = normalize_email(email)
    user = db.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    if user is None:
        logger.info("Authentication rejected: account lookup found no match.")
        return None
    if not verify_password(password, user.hashed_password):
        logger.info("Authentication rejected: password verification failed.")
        return None
    logger.info("Authentication credentials verified.")
    return user

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.auth import RegisterRequest


class DuplicateEmailError(Exception):
    pass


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
    if user is None or not verify_password(password, user.hashed_password):
        return None
    return user

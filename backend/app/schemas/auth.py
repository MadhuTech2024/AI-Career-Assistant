from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)

from app.core.security import PASSWORD_MAX_BYTES, PASSWORD_MIN_LENGTH

FullName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]
Password = Annotated[
    SecretStr,
    Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_BYTES),
]


class RegisterRequest(BaseModel):
    full_name: FullName
    email: EmailStr
    password: Password

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, email):
        return email.strip().lower() if isinstance(email, str) else email

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: SecretStr) -> SecretStr:
        if len(password.get_secret_value().encode("utf-8")) > PASSWORD_MAX_BYTES:
            raise ValueError("Password must be at most 72 UTF-8 bytes.")
        if not password.get_secret_value().strip():
            raise ValueError("Password cannot contain only whitespace.")
        return password


class LoginRequest(BaseModel):
    email: EmailStr
    password: SecretStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, email):
        return email.strip().lower() if isinstance(email, str) else email

    @field_validator("password")
    @classmethod
    def login_password_fits_bcrypt(cls, password: SecretStr) -> SecretStr:
        if len(password.get_secret_value().encode("utf-8")) > PASSWORD_MAX_BYTES:
            raise ValueError("Password must be at most 72 UTF-8 bytes.")
        return password


class UserProfileResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=32, max_length=512)
    password: Password


class PasswordResetResponse(BaseModel):
    message: str

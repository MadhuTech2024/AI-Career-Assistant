from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import (
    Field,
    NonNegativeInt,
    PositiveInt,
    SecretStr,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "AI Career Assistant API"
    environment: str = "development"
    database_url: str
    cors_origins: list[str] = ["http://localhost:5173"]
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: PositiveInt = 30
    resume_upload_dir: Path = BACKEND_ROOT / "uploads"
    max_resume_upload_size_bytes: PositiveInt = 5 * 1024 * 1024
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.8-flash"
    gemini_cover_letter_timeout_ms: int = Field(default=30000, ge=1000, le=30000)
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str | None = None
    gmail_oauth_pkce_secret: SecretStr | None = None
    gmail_frontend_return_url: str | None = None
    gmail_token_encryption_keys: SecretStr | None = None
    gmail_token_encryption_active_version: str | None = None
    automation_greenhouse_boards: str = ""
    automation_lever_sites: str = ""
    automation_max_results: PositiveInt = 20
    automation_max_sources: PositiveInt = 5
    automation_source_min_interval_seconds: NonNegativeInt = 60
    automation_navigation_timeout_ms: PositiveInt = 15000
    automation_run_timeout_seconds: PositiveInt = 90
    automation_max_description_chars: PositiveInt = 12000
    automation_history_ttl_seconds: PositiveInt = 3600
    automation_history_max_entries: PositiveInt = 500
    automation_headless: bool = True
    automation_chromium_executable: Path | None = None
    job_discovery_enabled: bool = True
    job_discovery_ashby_boards: str = ""
    job_discovery_lever_eu_sites: str = ""
    job_discovery_cache_ttl_seconds: PositiveInt = 300
    job_discovery_request_timeout_seconds: PositiveInt = 10
    job_discovery_max_concurrency: PositiveInt = 5
    job_discovery_default_page_size: PositiveInt = 20
    job_discovery_max_page_size: PositiveInt = 50

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("automation_chromium_executable", mode="before")
    @classmethod
    def blank_chromium_path_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("google_redirect_uri")
    @classmethod
    def validate_google_redirect_uri(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        from urllib.parse import urlsplit

        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or value != value.strip()
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or (
                parsed.scheme == "http"
                and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            )
        ):
            raise ValueError(
                "Google redirect URI must use HTTPS, except for localhost development."
            )
        return value

    @field_validator("gmail_oauth_pkce_secret", mode="before")
    @classmethod
    def validate_gmail_oauth_pkce_secret(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            secret = value.get_secret_value()
        elif isinstance(value, str):
            secret = value
        else:
            raise ValueError("Gmail OAuth PKCE secret is invalid.")
        if not secret.strip() or len(secret.encode("utf-8")) < 32:
            raise ValueError(
                "Gmail OAuth PKCE secret must contain at least 32 bytes."
            )
        return value

    @field_validator("gmail_frontend_return_url")
    @classmethod
    def validate_gmail_frontend_return_url(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None or not value.strip():
            return None
        from urllib.parse import urlsplit

        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or value != value.strip()
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or (
                parsed.scheme == "http"
                and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            )
        ):
            raise ValueError(
                "Gmail frontend return URL must use HTTPS, except for localhost development."
            )
        return value

    @field_validator("gmail_token_encryption_active_version")
    @classmethod
    def validate_gmail_active_key_version(
        cls,
        value: str | None,
    ) -> str | None:
        if value is not None and (
            not value
            or value != value.strip()
            or len(value) > 64
            or not all(char.isalnum() or char in "._-" for char in value)
        ):
            raise ValueError("Gmail encryption key version is invalid.")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()

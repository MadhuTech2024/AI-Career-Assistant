from app.core.config import Settings
from app.services.password_reset import (
    build_reset_link,
    get_password_reset_email_provider,
)


def test_disabled_password_reset_provider_reports_not_delivered() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        password_reset_email_mode="disabled",
    )
    provider = get_password_reset_email_provider(settings)

    result = provider.deliver(
        recipient="person@example.com",
        reset_token="secret-reset-token",
        settings=settings,
    )

    assert result.delivered is False
    assert result.provider == "disabled"


def test_reset_link_contains_token_in_query_only() -> None:
    link = build_reset_link(
        "https://example.com/reset-password",
        "single-use-reset-token",
    )

    assert link == (
        "https://example.com/reset-password?"
        "token=single-use-reset-token"
    )


def test_smtp_provider_reports_missing_configuration_without_secrets() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        password_reset_email_mode="smtp",
        password_reset_url="https://example.com/reset-password",
    )
    provider = get_password_reset_email_provider(settings)

    status = provider.status(settings)

    assert status.configured is False
    assert status.provider == "smtp"


def test_production_reset_url_is_canonical_even_if_environment_value_is_localhost() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        environment="production",
        cookie_secure=True,
        cors_origins=["https://ai-career-assistant-portal.vercel.app"],
        password_reset_url="http://localhost:5173/reset-password",
    )

    assert settings.password_reset_url == (
        "https://ai-career-assistant-portal.vercel.app/reset-password"
    )

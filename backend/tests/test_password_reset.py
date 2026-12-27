import smtplib
from unittest.mock import Mock, patch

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

    assert result.accepted is False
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
    assert status.missing_configuration == (
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_FROM_EMAIL",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
    )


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


def _smtp_settings(port: int) -> Settings:
    return Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        password_reset_email_mode="smtp",
        password_reset_url="https://example.com/reset-password",
        smtp_host="smtp.resend.com",
        smtp_port=port,
        smtp_username="resend",
        smtp_password="test-resend-api-key",
        smtp_from_email="Career Assistant <noreply@example.com>",
        smtp_use_tls=True,
    )


def test_smtp_465_uses_implicit_tls_and_accepts_email() -> None:
    settings = _smtp_settings(465)
    with patch("app.services.password_reset.smtplib.SMTP_SSL") as smtp_ssl:
        client = smtp_ssl.return_value

        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="reset-token",
            settings=settings,
        )

    assert result.status == "accepted"
    assert result.accepted is True
    assert result.error_category is None
    smtp_ssl.assert_called_once()
    client.starttls.assert_not_called()
    client.login.assert_called_once_with("resend", "test-resend-api-key")
    client.send_message.assert_called_once()
    assert "token=reset-token" in client.send_message.call_args.args[0].get_content()


def test_smtp_587_uses_starttls() -> None:
    settings = _smtp_settings(587)
    with patch("app.services.password_reset.smtplib.SMTP") as smtp:
        client = smtp.return_value

        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="reset-token",
            settings=settings,
        )

    assert result.status == "accepted"
    smtp.assert_called_once_with("smtp.resend.com", 587, timeout=10)
    client.starttls.assert_called_once()


def test_smtp_authentication_failure_is_safely_reported() -> None:
    settings = _smtp_settings(465)
    client = Mock()
    client.login.side_effect = smtplib.SMTPAuthenticationError(535, b"denied")
    with patch("app.services.password_reset.smtplib.SMTP_SSL") as smtp_ssl:
        smtp_ssl.return_value.login = client.login

        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="reset-token",
            settings=settings,
        )

    assert result.accepted is False
    assert result.status == "failed"
    assert result.message == "SMTP delivery failed."
    assert result.error_category == "authentication"


def test_smtp_connection_failure_is_safely_reported() -> None:
    settings = _smtp_settings(465)
    with patch(
        "app.services.password_reset.smtplib.SMTP_SSL",
        side_effect=smtplib.SMTPConnectError(421, b"unavailable"),
    ):
        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="reset-token",
            settings=settings,
        )

    assert result.accepted is False
    assert result.status == "failed"
    assert result.message == "SMTP delivery failed."
    assert result.error_category == "connection"


def test_smtp_recipient_rejection_is_safely_reported() -> None:
    settings = _smtp_settings(465)
    with patch("app.services.password_reset.smtplib.SMTP_SSL") as smtp_ssl:
        smtp_ssl.return_value.send_message.side_effect = smtplib.SMTPRecipientsRefused(
            {"private-recipient@example.com": (550, b"private rejection detail")}
        )

        result = get_password_reset_email_provider(settings).deliver(
            recipient="private-recipient@example.com",
            reset_token="private-reset-token",
            settings=settings,
        )

    assert result.accepted is False
    assert result.status == "failed"
    assert result.error_category == "recipient_rejected"
    assert result.message == "SMTP delivery failed."


def test_smtp_timeout_is_safely_reported() -> None:
    settings = _smtp_settings(465)
    with patch("app.services.password_reset.smtplib.SMTP_SSL") as smtp_ssl:
        smtp_ssl.return_value.login.side_effect = TimeoutError(
            "private timeout detail"
        )

        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="private-reset-token",
            settings=settings,
        )

    assert result.accepted is False
    assert result.status == "failed"
    assert result.error_category == "timeout"
    assert result.message == "SMTP delivery failed."


def test_resend_api_provider_accepts_email_and_reports_status() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        password_reset_email_mode="resend_api",
        password_reset_url="https://ai-career-assistant-portal.vercel.app/reset-password",
        resend_api_key="re_test_api_key",
        resend_from_email="AI Career Assistant <noreply@verified.example.com>",
    )
    provider = get_password_reset_email_provider(settings)
    assert provider.status(settings).configured is True
    assert provider.status(settings).provider == "resend_api"

    mock_response = Mock(status_code=200)
    with patch("app.services.password_reset.httpx.post", return_value=mock_response) as post:
        result = provider.deliver(
            recipient="person@example.com",
            reset_token="reset-token-123",
            settings=settings,
        )

    assert result.accepted is True
    assert result.provider == "resend_api"
    assert result.status == "accepted"
    post.assert_called_once()
    call_kwargs = post.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer re_test_api_key"
    assert "token=reset-token-123" in call_kwargs["json"]["text"]


def test_resend_api_rejections_are_safely_categorized() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        password_reset_email_mode="resend_api",
        password_reset_url="https://ai-career-assistant-portal.vercel.app/reset-password",
        resend_api_key="re_test_api_key",
        resend_from_email="AI Career Assistant <onboarding@resend.dev>",
    )
    provider = get_password_reset_email_provider(settings)
    for status_code, expected_category in (
        (401, "authentication"),
        (403, "sender_or_domain_rejected"),
        (422, "invalid_sender_or_recipient"),
        (429, "rate_limited"),
    ):
        with patch(
            "app.services.password_reset.httpx.post",
            return_value=Mock(status_code=status_code),
        ):
            result = provider.deliver(
                recipient="private@example.com",
                reset_token="secret-token",
                settings=settings,
            )
        assert result.accepted is False
        assert result.error_category == expected_category


def test_production_smtp_resend_falls_back_to_https_on_blocked_port_timeout() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        environment="production",
        cookie_secure=True,
        cors_origins=["https://ai-career-assistant-portal.vercel.app"],
        password_reset_email_mode="smtp",
        smtp_host="smtp.resend.com",
        smtp_port=465,
        smtp_username="resend",
        smtp_password="re_prod_test_key",
        smtp_from_email="AI Career Assistant <noreply@verified.example.com>",
        smtp_use_tls=True,
    )
    with (
        patch(
            "app.services.password_reset.smtplib.SMTP_SSL",
            side_effect=TimeoutError("blocked port 465"),
        ),
        patch(
            "app.services.password_reset.httpx.post",
            return_value=Mock(status_code=200),
        ) as post,
    ):
        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="prod-reset-token",
            settings=settings,
        )

    assert result.accepted is True
    assert result.provider == "resend_api"
    assert result.status == "accepted"
    post.assert_called_once()


def test_production_smtp_resend_does_not_fallback_on_auth_error() -> None:
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        environment="production",
        cookie_secure=True,
        cors_origins=["https://ai-career-assistant-portal.vercel.app"],
        password_reset_email_mode="smtp",
        smtp_host="smtp.resend.com",
        smtp_port=465,
        smtp_username="resend",
        smtp_password="re_prod_test_key",
        smtp_from_email="AI Career Assistant <noreply@verified.example.com>",
        smtp_use_tls=True,
    )
    with (
        patch("app.services.password_reset.smtplib.SMTP_SSL") as smtp_ssl,
        patch("app.services.password_reset.httpx.post") as post,
    ):
        smtp_ssl.return_value.login.side_effect = smtplib.SMTPAuthenticationError(
            535, b"bad auth"
        )
        result = get_password_reset_email_provider(settings).deliver(
            recipient="person@example.com",
            reset_token="prod-reset-token",
            settings=settings,
        )

    assert result.accepted is False
    assert result.error_category == "authentication"
    post.assert_not_called()

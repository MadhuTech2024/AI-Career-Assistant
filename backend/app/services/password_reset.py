import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit, urlunsplit
from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class PasswordResetDelivery:
    delivered: bool
    provider: str
    message: str
    status: str = "failed"


@dataclass(frozen=True)
class PasswordResetProviderStatus:
    configured: bool
    provider: str
    message: str


class PasswordResetEmailProvider:
    def status(self, settings: Settings) -> PasswordResetProviderStatus:
        del settings
        return PasswordResetProviderStatus(
            configured=False,
            provider="disabled",
            message="Password-reset email delivery is disabled.",
        )

    def deliver(
        self,
        *,
        recipient: str,
        reset_token: str,
        settings: Settings,
    ) -> PasswordResetDelivery:
        del recipient
        del reset_token
        del settings
        return PasswordResetDelivery(
            delivered=False,
            provider="disabled",
            message="Password-reset email delivery is not configured.",
            status="disabled",
        )


class SMTPPasswordResetEmailProvider(PasswordResetEmailProvider):
    def status(self, settings: Settings) -> PasswordResetProviderStatus:
        missing = []
        if not settings.smtp_host:
            missing.append("SMTP_HOST")
        if not settings.smtp_port:
            missing.append("SMTP_PORT")
        if not settings.smtp_from_email:
            missing.append("SMTP_FROM_EMAIL")
        if settings.smtp_username and not settings.smtp_password:
            missing.append("SMTP_PASSWORD")
        if not settings.password_reset_url:
            missing.append("PASSWORD_RESET_URL")

        if missing:
            return PasswordResetProviderStatus(
                configured=False,
                provider="smtp",
                message="SMTP configuration is incomplete.",
            )
        return PasswordResetProviderStatus(
            configured=True,
            provider="smtp",
            message="SMTP configuration is complete.",
        )

    def deliver(
        self,
        *,
        recipient: str,
        reset_token: str,
        settings: Settings,
    ) -> PasswordResetDelivery:
        reset_link = build_reset_link(settings.password_reset_url, reset_token)
        if not reset_link:
            return PasswordResetDelivery(
                delivered=False,
                provider="smtp",
                message="Password-reset URL is not configured.",
                status="not_configured",
            )
        if (
            not settings.smtp_host
            or not settings.smtp_port
            or not settings.smtp_from_email
        ):
            return PasswordResetDelivery(
                delivered=False,
                provider="smtp",
                message="SMTP configuration is incomplete.",
                status="not_configured",
            )

        message = EmailMessage()
        message["Subject"] = "Reset your AI Career Assistant password"
        message["From"] = settings.smtp_from_email
        message["To"] = recipient
        message.set_content(
            "A password reset was requested for your account.\n\n"
            f"Reset your password: {reset_link}\n\n"
            "If you did not request this, ignore this email."
        )
        try:
            with smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=10,
            ) as client:
                if settings.smtp_use_tls:
                    client.starttls()
                if settings.smtp_username:
                    password = (
                        settings.smtp_password.get_secret_value()
                        if settings.smtp_password
                        else ""
                    )
                    client.login(settings.smtp_username, password)
                client.send_message(message)
        except (smtplib.SMTPException, OSError, TimeoutError):
            return PasswordResetDelivery(
                delivered=False,
                provider="smtp",
                message="SMTP delivery failed.",
                status="failed",
            )
        return PasswordResetDelivery(
            delivered=True,
            provider="smtp",
            message="SMTP server accepted the password-reset email.",
            status="accepted",
        )


def get_password_reset_email_provider(settings: Settings) -> PasswordResetEmailProvider:
    if settings.password_reset_email_mode == "smtp":
        return SMTPPasswordResetEmailProvider()
    return PasswordResetEmailProvider()


def build_reset_link(base_url: str | None, token: str) -> str | None:
    if not base_url:
        return None
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.query or parsed.fragment:
        return None
    query = urlencode({"token": token})
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, query, ""),
    )

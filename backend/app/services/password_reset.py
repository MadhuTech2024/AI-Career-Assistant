from dataclasses import dataclass
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit, urlunsplit

from app.core.config import Settings


@dataclass(frozen=True)
class PasswordResetDelivery:
    accepted: bool
    provider: str
    message: str
    status: str = "failed"
    error_category: str | None = None


@dataclass(frozen=True)
class PasswordResetProviderStatus:
    configured: bool
    provider: str
    message: str
    missing_configuration: tuple[str, ...] = ()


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
            accepted=False,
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
        if not settings.smtp_username:
            missing.append("SMTP_USERNAME")
        if (
            settings.smtp_password is None
            or not settings.smtp_password.get_secret_value().strip()
        ):
            missing.append("SMTP_PASSWORD")
        if not settings.password_reset_url:
            missing.append("PASSWORD_RESET_URL")

        if missing:
            return PasswordResetProviderStatus(
                configured=False,
                provider="smtp",
                message="SMTP configuration is incomplete.",
                missing_configuration=tuple(missing),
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
                accepted=False,
                provider="smtp",
                message="Password-reset URL is not configured.",
                status="not_configured",
            )
        if (
            not settings.smtp_host
            or not settings.smtp_port
            or not settings.smtp_from_email
            or not settings.smtp_username
            or settings.smtp_password is None
            or not settings.smtp_password.get_secret_value().strip()
        ):
            return PasswordResetDelivery(
                accepted=False,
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
            password = (
                settings.smtp_password.get_secret_value()
                if settings.smtp_password
                else ""
            )
            tls_context = ssl.create_default_context()
            if settings.smtp_port == 465:
                client = smtplib.SMTP_SSL(
                    settings.smtp_host,
                    settings.smtp_port,
                    timeout=10,
                    context=tls_context,
                )
            else:
                client = smtplib.SMTP(
                    settings.smtp_host,
                    settings.smtp_port,
                    timeout=10,
                )
            with client:
                if settings.smtp_port != 465 and settings.smtp_use_tls:
                    client.starttls(context=tls_context)
                client.login(settings.smtp_username or "", password)
                client.send_message(message)
        except (smtplib.SMTPException, OSError, TimeoutError) as exc:
            if isinstance(exc, smtplib.SMTPAuthenticationError):
                error_category = "authentication"
            elif isinstance(exc, smtplib.SMTPConnectError):
                error_category = "connection"
            elif isinstance(exc, TimeoutError):
                error_category = "timeout"
            elif isinstance(exc, smtplib.SMTPRecipientsRefused):
                error_category = "recipient_rejected"
            elif isinstance(exc, smtplib.SMTPResponseException):
                error_category = "smtp_rejected"
            elif isinstance(exc, OSError):
                error_category = "connection"
            else:
                error_category = "smtp_error"
            return PasswordResetDelivery(
                accepted=False,
                provider="smtp",
                message="SMTP delivery failed.",
                status="failed",
                error_category=error_category,
            )
        return PasswordResetDelivery(
            accepted=True,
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

import ipaddress
import json
import socket
import time
from urllib.parse import urlsplit

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Route,
    TimeoutError as PlaywrightTimeoutError,
)

from app.automation.browser import launch_chromium, start_playwright
from app.core.config import Settings

APPROVED_API_HOSTS = frozenset({"boards-api.greenhouse.io", "api.lever.co"})
MAX_API_RESPONSE_BYTES = 5 * 1024 * 1024


class BrowserAutomationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def validate_source_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise BrowserAutomationError(
            "source_url_blocked",
            "The requested source URL is invalid.",
        ) from exc
    if parsed.scheme != "https" or parsed.hostname not in APPROVED_API_HOSTS:
        raise BrowserAutomationError(
            "source_url_blocked",
            "Navigation is restricted to approved public job API hosts.",
        )
    if parsed.username is not None or parsed.password is not None:
        raise BrowserAutomationError(
            "source_url_blocked",
            "Navigation URLs cannot contain credentials.",
        )
    try:
        if parsed.port not in (None, 443):
            raise BrowserAutomationError(
                "source_url_blocked",
                "Navigation to non-standard ports is blocked.",
            )
        addresses = {
            entry[4][0]
            for entry in socket.getaddrinfo(
                parsed.hostname,
                443,
                type=socket.SOCK_STREAM,
            )
        }
    except (OSError, ValueError) as exc:
        raise BrowserAutomationError(
            "source_unavailable",
            "The configured public job source could not be resolved.",
        ) from exc
    if not addresses or any(
        not ipaddress.ip_address(address).is_global for address in addresses
    ):
        raise BrowserAutomationError(
            "source_url_blocked",
            "Navigation to private or internal network addresses is blocked.",
        )
    return value


class BrowserManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._pages_created = 0
        self._deadline = 0.0

    def __enter__(self) -> "BrowserManager":
        try:
            self._deadline = (
                time.monotonic()
                + self.settings.automation_run_timeout_seconds
            )
            self._playwright = start_playwright()
            self._browser = launch_chromium(self._playwright, self.settings)
            self._context = self._browser.new_context(
                accept_downloads=False,
                java_script_enabled=False,
                service_workers="block",
            )
            self._context.route("**/*", self._guard_request)
        except Exception as exc:
            try:
                self.close()
            except BrowserAutomationError:
                pass
            if isinstance(exc, BrowserAutomationError):
                raise
            raise BrowserAutomationError(
                "browser_unavailable",
                "The browser could not be started.",
            ) from exc
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        del exc_type, exc_value, traceback
        self.close()

    def _guard_request(self, route: Route) -> None:
        try:
            validate_source_url(route.request.url)
        except BrowserAutomationError:
            route.abort("blockedbyclient")
            return
        route.continue_()

    def new_page(self) -> Page:
        if self._context is None:
            raise BrowserAutomationError(
                "browser_not_initialized",
                "The browser session is not available.",
            )
        if self._pages_created >= self.settings.automation_max_sources:
            raise BrowserAutomationError(
                "page_limit_exceeded",
                "The configured browser page limit has been reached.",
            )
        remaining_ms = int((self._deadline - time.monotonic()) * 1000)
        if remaining_ms <= 0:
            raise BrowserAutomationError(
                "run_timeout",
                "The job discovery run exceeded its time limit.",
            )
        page = self._context.new_page()
        page.set_default_navigation_timeout(
            min(
                self.settings.automation_navigation_timeout_ms,
                remaining_ms,
            )
        )
        page.set_default_timeout(
            min(
                self.settings.automation_navigation_timeout_ms,
                remaining_ms,
            )
        )
        self._pages_created += 1
        return page

    def fetch_json(self, url: str) -> object:
        page: Page | None = None
        try:
            safe_url = validate_source_url(url)
            page = self.new_page()
            try:
                response = page.goto(
                    safe_url,
                    wait_until="domcontentloaded",
                )
            except PlaywrightTimeoutError as exc:
                raise BrowserAutomationError(
                    "navigation_timeout",
                    "The configured public job source exceeded the navigation time limit.",
                ) from exc
            if response is None:
                raise BrowserAutomationError(
                    "source_unavailable",
                    "The configured public job source returned no response.",
                )
            if response.status >= 400:
                if response.status in (401, 403, 429):
                    raise BrowserAutomationError(
                        "source_requires_manual_access",
                        "The public source blocked automated access; use it manually.",
                    )
                raise BrowserAutomationError(
                    "source_unavailable",
                    "The configured public job source returned an error.",
                )
            body = response.body()
            if len(body) > MAX_API_RESPONSE_BYTES:
                raise BrowserAutomationError(
                    "source_response_too_large",
                    "The configured source response exceeded the size limit.",
                )
            content_type = response.headers.get("content-type", "").casefold()
            if "application/json" not in content_type:
                body_text = body.decode("utf-8", errors="ignore").casefold()
                if any(
                    marker in body_text
                    for marker in (
                        "captcha",
                        "verify you are human",
                        "unusual traffic",
                        "automated access",
                    )
                ):
                    raise BrowserAutomationError(
                        "source_requires_manual_access",
                        "The public source requires manual access.",
                    )
                raise BrowserAutomationError(
                    "invalid_source_response",
                    "The configured source did not return JSON job data.",
                )
            try:
                return json.loads(body)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise BrowserAutomationError(
                    "invalid_source_response",
                    "The configured source returned invalid JSON.",
                ) from exc
        except BrowserAutomationError:
            raise
        except Exception as exc:
            raise BrowserAutomationError(
                "source_unavailable",
                "The configured public job source could not be reached.",
            ) from exc
        finally:
            if page is not None:
                page.close()

    def close(self) -> None:
        first_error: Exception | None = None
        if self._context is not None:
            try:
                self._context.close()
            except Exception as exc:
                first_error = exc
            self._context = None
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception as exc:
                first_error = first_error or exc
            self._browser = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception as exc:
                first_error = first_error or exc
            self._playwright = None
        if first_error is not None:
            raise BrowserAutomationError(
                "browser_cleanup_failed",
                "The browser session could not be cleaned up completely.",
            ) from first_error

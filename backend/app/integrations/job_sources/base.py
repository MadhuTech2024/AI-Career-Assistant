import asyncio
import ipaddress
import json
import socket
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from app.automation.job_normalizer import RawJobListing

MAX_PROVIDER_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_PROVIDER_RETRIES = 2
APPROVED_API_HOSTS = frozenset(
    {
        "boards-api.greenhouse.io",
        "api.lever.co",
        "api.eu.lever.co",
        "api.ashbyhq.com",
        "himalayas.app",
        "jobicy.com",
        "remotive.com",
        "www.arbeitnow.com",
    }
)


@dataclass(frozen=True)
class JobBoard:
    provider: str
    board_name: str
    company_name: str
    api_host: str
    search_query: str = ""


class JobSourceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class JobSourceProvider(Protocol):
    provider: str
    display_name: str
    api_host: str

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]: ...


def _validate_provider_host(url: str) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in APPROVED_API_HOSTS
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise JobSourceError(
            "provider_url_blocked",
            "The provider URL is not on the approved public API host list.",
        )
    try:
        addresses = {
            entry[4][0]
            for entry in socket.getaddrinfo(
                parsed.hostname,
                443,
                type=socket.SOCK_STREAM,
            )
        }
    except OSError as exc:
        raise JobSourceError(
            "provider_unavailable",
            "The configured public job source could not be resolved.",
        ) from exc
    if not addresses or any(
        not ipaddress.ip_address(address).is_global for address in addresses
    ):
        raise JobSourceError(
            "provider_url_blocked",
            "The provider resolved to a non-public network address.",
        )


async def fetch_provider_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    timeout: float,
) -> object:
    _validate_provider_host(url)
    for attempt in range(MAX_PROVIDER_RETRIES + 1):
        try:
            async with client.stream(
                "GET",
                url,
                timeout=timeout,
                headers={"Accept": "application/json"},
            ) as response:
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < MAX_PROVIDER_RETRIES:
                        retry_after = response.headers.get("Retry-After")
                        try:
                            delay = min(max(float(retry_after or 0), 0.1), 2.0)
                        except ValueError:
                            delay = 0.25 * (2**attempt)
                        await asyncio.sleep(delay)
                        continue
                    raise JobSourceError(
                        "provider_unavailable",
                        "The public job provider is temporarily unavailable.",
                    )
                if response.status_code >= 400:
                    raise JobSourceError(
                        "provider_unavailable",
                        "The public job provider returned an error.",
                    )
                content_type = response.headers.get("content-type", "").casefold()
                if "application/json" not in content_type:
                    raise JobSourceError(
                        "invalid_provider_response",
                        "The public job provider returned a non-JSON response.",
                    )
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_PROVIDER_RESPONSE_BYTES:
                        raise JobSourceError(
                            "provider_response_too_large",
                            "The public job provider response exceeded the size limit.",
                        )
                try:
                    return json.loads(body)
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    raise JobSourceError(
                        "invalid_provider_response",
                        "The public job provider returned invalid JSON.",
                    ) from exc
        except JobSourceError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt < MAX_PROVIDER_RETRIES:
                await asyncio.sleep(0.25 * (2**attempt))
                continue
            raise JobSourceError(
                "provider_unavailable",
                "The public job provider could not be reached.",
            ) from exc
    raise JobSourceError(
        "provider_unavailable",
        "The public job provider could not be reached.",
    )

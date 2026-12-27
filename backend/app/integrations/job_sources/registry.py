from urllib.parse import urlencode

from app.automation.job_discovery import (
    JobSourceConfigurationError,
    parse_board_setting,
)
from app.core.config import Settings
from app.integrations.job_sources.ashby import AshbyProvider
from app.integrations.job_sources.base import JobBoard, JobSourceProvider
from app.integrations.job_sources.greenhouse import GreenhouseProvider
from app.integrations.job_sources.lever import LeverProvider
from app.integrations.job_sources.public_feeds import (
    ArbeitnowProvider,
    HimalayasProvider,
    JobicyProvider,
    RemotiveProvider,
)
from app.schemas.job_discovery import (
    ExternalSearchLink,
    JobProvider,
    JobSearchRequest,
    ProviderCapability,
)

PUBLIC_FEED_PROVIDERS: frozenset[str] = frozenset(
    {"himalayas", "jobicy", "remotive", "arbeitnow"}
)

API_PROVIDERS: dict[str, JobSourceProvider] = {
    "himalayas": HimalayasProvider(),
    "jobicy": JobicyProvider(),
    "remotive": RemotiveProvider(),
    "arbeitnow": ArbeitnowProvider(),
    "greenhouse": GreenhouseProvider(),
    "lever": LeverProvider(),
    "ashby": AshbyProvider(),
}

EXTERNAL_PROVIDERS: dict[str, tuple[str, str]] = {
    "linkedin": (
        "External Search — LinkedIn",
        "https://www.linkedin.com/jobs/search/",
    ),
    "indeed": ("External Search — Indeed", "https://www.indeed.com/jobs"),
    "naukri": ("External Search — Naukri", "https://www.naukri.com/jobs/"),
    "wellfound": ("External Search — Wellfound", "https://wellfound.com/jobs"),
    "internshala": (
        "External Search — Internshala",
        "https://internshala.com/internships/",
    ),
    "foundit": (
        "External Search — Foundit",
        "https://www.foundit.in/srp/results",
    ),
}


def configured_boards(
    settings: Settings,
    providers: list[JobProvider],
    *,
    search_query: str = "",
) -> list[JobBoard]:
    boards: list[JobBoard] = []
    if settings.job_discovery_public_feeds_enabled:
        for provider_name in ("himalayas", "jobicy", "remotive", "arbeitnow"):
            if provider_name not in providers:
                continue
            adapter = API_PROVIDERS[provider_name]
            boards.append(
                JobBoard(
                    provider=provider_name,
                    board_name="public",
                    company_name=adapter.display_name,
                    api_host=adapter.api_host,
                    search_query=search_query,
                )
            )
    configs = {
        "greenhouse": (
            settings.automation_greenhouse_boards,
            "boards-api.greenhouse.io",
        ),
        "lever": (settings.automation_lever_sites, "api.lever.co"),
        "lever_eu": (settings.job_discovery_lever_eu_sites, "api.eu.lever.co"),
        "ashby": (
            settings.job_discovery_ashby_boards,
            "api.ashbyhq.com",
        ),
    }
    for key, (raw_value, host) in configs.items():
        provider = "lever" if key == "lever_eu" else key
        if provider not in providers or not raw_value:
            continue
        boards.extend(
            JobBoard(
                provider=provider,
                board_name=board.board_name,
                company_name=board.company_name,
                api_host=host,
            )
            for board in parse_board_setting(raw_value, provider)
        )
    if len(boards) > 34:
        raise JobSourceConfigurationError(
            "No more than 30 employer public boards may be configured."
        )
    return boards


def external_search_url(
    provider: str,
    request: JobSearchRequest,
) -> str:
    _, base_url = EXTERNAL_PROVIDERS[provider]
    keywords = request.keywords or ""
    if request.skills:
        keywords = " ".join(filter(None, [keywords, *request.skills]))
    if request.company:
        keywords = " ".join(filter(None, [keywords, request.company]))
    params: dict[str, str] = {}
    if provider == "linkedin":
        if keywords:
            params["keywords"] = keywords
        if request.location:
            params["location"] = request.location
        params["f_TPR"] = _linkedin_posted_filter(request.posted_within_days)
        params = {key: value for key, value in params.items() if value}
    elif provider == "indeed":
        if keywords:
            params["q"] = keywords
        if request.location:
            params["l"] = request.location
        if request.posted_within_days is not None:
            params["fromage"] = str(request.posted_within_days)
    elif provider == "naukri":
        if keywords:
            params["k"] = keywords
        if request.location:
            params["l"] = request.location
    elif provider == "wellfound":
        if keywords:
            params["query"] = keywords
        if request.location:
            params["location"] = request.location
    elif provider == "internshala":
        if keywords:
            params["search"] = keywords
        if request.location:
            params["location"] = request.location
        params["employment_type"] = "internship"
    else:
        if keywords:
            params["query"] = keywords
        if request.location:
            params["locations"] = request.location
    return f"{base_url}?{urlencode(params)}" if params else base_url


def _linkedin_posted_filter(days: int | None) -> str:
    if days is None:
        return ""
    seconds = days * 24 * 60 * 60
    return f"r{seconds}"


def provider_capabilities(
    settings: Settings,
    providers: list[JobProvider] | None = None,
    request: JobSearchRequest | None = None,
) -> tuple[list[ProviderCapability], list[ExternalSearchLink]]:
    selected = (
        providers
        if providers is not None
        else list((*API_PROVIDERS.keys(), *EXTERNAL_PROVIDERS.keys()))
    )
    try:
        boards = configured_boards(settings, selected)
    except (ValueError, JobSourceConfigurationError):
        boards = []
        invalid_configuration = True
    else:
        invalid_configuration = False

    capabilities: list[ProviderCapability] = []
    external_links: list[ExternalSearchLink] = []
    for provider in selected:
        if provider in API_PROVIDERS:
            count = sum(board.provider == provider for board in boards)
            status = (
                "disabled"
                if not settings.job_discovery_enabled
                else "error"
                if invalid_configuration
                else "active"
                if count
                else "requires_configuration"
            )
            capabilities.append(
                ProviderCapability(
                    provider=provider,
                    display_name=API_PROVIDERS[provider].display_name,
                    integration_type="public_api",
                    status=status,
                    supports_live_results=bool(count) and settings.job_discovery_enabled,
                    configured_boards=count,
                    message=(
                        None
                        if count
                        else (
                            "Public feed discovery is disabled in server configuration."
                            if provider in PUBLIC_FEED_PROVIDERS
                            else "Configure an employer board identifier to enable live listings."
                        )
                    ),
                )
            )
            continue
        if provider not in EXTERNAL_PROVIDERS:
            continue
        display_name, _ = EXTERNAL_PROVIDERS[provider]
        status = "active" if settings.job_discovery_enabled else "disabled"
        search_url = (
            external_search_url(provider, request)
            if request is not None
            else None
        )
        capabilities.append(
            ProviderCapability(
                provider=provider,
                display_name=display_name,
                integration_type="external_search",
                status=status,
                supports_live_results=False,
                search_url=search_url,
                message="Opens the provider's own search page; no listings are retrieved here.",
            )
        )
        if search_url is not None:
            external_links.append(
                ExternalSearchLink(
                    provider=provider,
                    display_name=display_name,
                    status=status,
                    search_url=search_url,
                )
            )
    return capabilities, external_links

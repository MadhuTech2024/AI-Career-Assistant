import re
from dataclasses import dataclass
from urllib.parse import quote

from app.automation.browser_manager import BrowserManager
from app.automation.job_extractors import (
    extract_greenhouse_jobs,
    extract_lever_jobs,
)
from app.automation.job_normalizer import RawJobListing
from app.core.config import Settings

BOARD_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
MAX_RESULTS_PER_SOURCE = 150


@dataclass(frozen=True)
class JobBoard:
    board_name: str
    company_name: str
    provider: str


class JobSourceConfigurationError(Exception):
    pass


def parse_board_setting(value: str, provider: str) -> list[JobBoard]:
    boards: list[JobBoard] = []
    for entry in value.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        board_name, separator, company_name = entry.partition("=")
        board_name = board_name.strip()
        company_name = company_name.strip()
        if (
            not separator
            or not BOARD_NAME.fullmatch(board_name)
            or not company_name
            or len(company_name) > 200
        ):
            raise JobSourceConfigurationError(
                f"Invalid {provider} board configuration."
            )
        boards.append(JobBoard(board_name, company_name, provider))
    return boards


def configured_job_sources(settings: Settings) -> list[JobBoard]:
    sources = parse_board_setting(
        settings.automation_greenhouse_boards,
        "greenhouse",
    )
    sources.extend(
        parse_board_setting(
            settings.automation_lever_sites,
            "lever",
        )
    )
    if len(sources) > min(settings.automation_max_sources, 10):
        raise JobSourceConfigurationError(
            "The number of configured job sources exceeds the safe limit."
        )
    return sources


def fetch_source_jobs(
    manager: BrowserManager,
    source: JobBoard,
    *,
    max_results: int,
) -> list[RawJobListing]:
    capped_results = min(max_results * 3, MAX_RESULTS_PER_SOURCE)
    if source.provider == "greenhouse":
        url = (
            "https://boards-api.greenhouse.io/v1/boards/"
            f"{quote(source.board_name, safe='')}/jobs?content=true"
        )
        payload = manager.fetch_json(url)
        return extract_greenhouse_jobs(
            payload,
            company=source.company_name,
            board_name=source.board_name,
        )[:capped_results]
    if source.provider == "lever":
        url = (
            f"https://api.lever.co/v0/postings/"
            f"{quote(source.board_name, safe='')}?mode=json"
        )
        payload = manager.fetch_json(url)
        return extract_lever_jobs(
            payload,
            company=source.company_name,
            site_name=source.board_name,
        )[:capped_results]
    raise JobSourceConfigurationError("Unsupported job source.")

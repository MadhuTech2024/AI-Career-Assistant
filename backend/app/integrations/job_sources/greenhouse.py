from urllib.parse import quote

import httpx

from app.automation.job_extractors import extract_greenhouse_jobs
from app.automation.job_normalizer import RawJobListing
from app.integrations.job_sources.base import JobBoard, fetch_provider_json


class GreenhouseProvider:
    provider = "greenhouse"
    display_name = "Greenhouse"
    api_host = "boards-api.greenhouse.io"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        board: JobBoard,
        timeout: float,
    ) -> list[RawJobListing]:
        token = quote(board.board_name, safe="")
        payload = await fetch_provider_json(
            client,
            f"https://{self.api_host}/v1/boards/{token}/jobs?content=true",
            timeout=timeout,
        )
        return extract_greenhouse_jobs(
            payload,
            company=board.company_name,
            board_name=board.board_name,
        )

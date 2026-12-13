import asyncio
import html
import re
from datetime import datetime
from typing import Any

import httpx

from core.schemas import Company, EmploymentType, NormalizedJob, SearchFilters
from scraping.base import (
    AdapterConfigError,
    AdapterFetchResult,
    AdapterRetrievalError,
    BaseJobScraperAdapter,
)
from scraping.registry import register_adapter

GREENHOUSE_API_BASE = "https://boards-api.greenhouse.io/v1/boards"


def _clean_html_to_text(raw_html: str | None) -> str | None:
    """Convert Greenhouse's HTML-encoded description into readable plain text."""
    if not raw_html:
        return None
    text = html.unescape(raw_html)
    # Turn block tags into newlines so descriptions remain readable
    text = re.sub(r"</?(p|div|br|li|h[1-6]|ul|ol)[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _infer_employment_type(title: str) -> EmploymentType:
    """Conservatively infer employment type only when unambiguous."""
    lowered = title.lower()
    if "intern" in lowered or "internship" in lowered:
        return EmploymentType.INTERNSHIP
    if "contract" in lowered or "contractor" in lowered:
        return EmploymentType.CONTRACT
    return EmploymentType.UNKNOWN


@register_adapter("greenhouse")
class GreenhouseAdapter(BaseJobScraperAdapter):
    """Reusable adapter for any company hosted on Greenhouse."""

    def __init__(self, timeout_seconds: float = 15.0, max_concurrency: int = 5):
        self.timeout_seconds = timeout_seconds
        self.max_concurrency = max_concurrency

    def _get_board_token(self, company: Company) -> str:
        token = company.scraper_config.settings.get("board_token")
        if not token or not isinstance(token, str):
            raise AdapterConfigError(
                f"Company '{company.id}' is missing a valid 'board_token' setting."
            )
        return token.strip()

    async def fetch_job_listings(
        self,
        company: Company,
        filters: SearchFilters,
    ) -> AdapterFetchResult:
        board_token = self._get_board_token(company)
        url = f"{GREENHOUSE_API_BASE}/{board_token}/jobs"

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.get(url)
                response.raise_for_status()
                payload: dict[str, Any] = response.json()
        except httpx.HTTPError as exc:
            raise AdapterRetrievalError(
                f"Failed to fetch Greenhouse listings for '{board_token}': {exc}"
            ) from exc

        raw_jobs = payload.get("jobs", [])
        jobs: list[NormalizedJob] = []

        for raw in raw_jobs:
            title = raw.get("title", "").strip()
            departments = raw.get("departments") or []
            department_name = departments[0].get("name") if departments else None
            location_name = (raw.get("location") or {}).get("name")

            jobs.append(
                NormalizedJob(
                    job_id=str(raw["id"]),
                    company_id=company.id,
                    title=title,
                    description=None,  # Populated in Stage 2 only for surviving jobs
                    location=location_name,
                    employment_type=_infer_employment_type(title),
                    department=department_name,
                    job_url=raw.get("absolute_url", ""),
                    posted_at=_parse_datetime(raw.get("first_published") or raw.get("updated_at")),
                    source=self.adapter_id,
                )
            )

        return AdapterFetchResult(jobs=jobs, is_complete=True)

    async def fetch_job_details(
        self,
        company: Company,
        jobs: list[NormalizedJob],
    ) -> AdapterFetchResult:
        if not jobs:
            return AdapterFetchResult(jobs=[], is_complete=True)

        board_token = self._get_board_token(company)
        semaphore = asyncio.Semaphore(self.max_concurrency)
        warnings: list[str] = []

        async def _fetch_single(client: httpx.AsyncClient, job: NormalizedJob) -> NormalizedJob:
            detail_url = f"{GREENHOUSE_API_BASE}/{board_token}/jobs/{job.job_id}"
            async with semaphore:
                try:
                    resp = await client.get(detail_url)
                    resp.raise_for_status()
                    data = resp.json()
                    description = _clean_html_to_text(data.get("content"))
                    return job.model_copy(update={"description": description})
                except httpx.HTTPError as exc:
                    warnings.append(f"Failed to fetch description for job {job.job_id}: {exc}")
                    return job

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            enriched = await asyncio.gather(*[_fetch_single(client, job) for job in jobs])

        return AdapterFetchResult(
            jobs=list(enriched),
            is_complete=(len(warnings) == 0),
            warnings=warnings,
        )
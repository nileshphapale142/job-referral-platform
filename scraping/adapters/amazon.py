import html
import re
from datetime import datetime
from typing import Any

import httpx

from core.schemas import Company, EmploymentType, NormalizedJob, SearchFilters
from scraping.base import (
    AdapterFetchResult,
    AdapterRetrievalError,
    BaseJobScraperAdapter,
)
from scraping.registry import register_adapter

AMAZON_SEARCH_API = "https://www.amazon.jobs/en/search.json"
AMAZON_JOB_BASE = "https://www.amazon.jobs"


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"</?(p|div|br|li|h[1-6]|ul|ol)[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _parse_posted_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _map_employment_type(schedule_type: str | None, title: str) -> EmploymentType:
    lowered_title = title.lower()
    if "intern" in lowered_title or "internship" in lowered_title:
        return EmploymentType.INTERNSHIP

    sched = (schedule_type or "").lower()
    if "full-time" in sched or "full time" in sched:
        return EmploymentType.FULL_TIME
    if "part-time" in sched or "part time" in sched:
        return EmploymentType.PART_TIME
    if "contract" in sched or "seasonal" in sched:
        return EmploymentType.CONTRACT
    return EmploymentType.UNKNOWN


def _build_full_description(raw: dict[str, Any]) -> str | None:
    sections: list[str] = []
    desc = _clean_text(raw.get("description"))
    if desc:
        sections.append(desc)

    basic = _clean_text(raw.get("basic_qualifications"))
    if basic:
        sections.append(f"Basic Qualifications:\n{basic}")

    preferred = _clean_text(raw.get("preferred_qualifications"))
    if preferred:
        sections.append(f"Preferred Qualifications:\n{preferred}")

    return "\n\n".join(sections) if sections else None


@register_adapter("amazon_custom")
class AmazonAdapter(BaseJobScraperAdapter):
    """Custom company adapter for Amazon / AWS (amazon.jobs public JSON search)."""

    def __init__(self, timeout_seconds: float = 15.0):
        self.timeout_seconds = timeout_seconds

    async def fetch_job_listings(
        self,
        company: Company,
        filters: SearchFilters,
    ) -> AdapterFetchResult:
        settings = company.scraper_config.settings
        page_size = min(int(settings.get("page_size", 100)), 100)  # Amazon returns 0 if > 100
        max_pages = int(settings.get("max_pages", 10))             # Guardrail for synchronous runtime
        business_category = settings.get("business_category")      # Optional, e.g. "amazon-web-services"

        jobs: list[NormalizedJob] = []
        seen_ids: set[str] = set()
        warnings: list[str] = []
        is_complete = True

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            headers={"User-Agent": "Mozilla/5.0 (compatible; JobDiscoveryBot/1.0)"},
        ) as client:
            for page_idx in range(max_pages):
                offset = page_idx * page_size
                params: list[tuple[str, str | int]] = [
                    ("offset", offset),
                    ("result_limit", page_size),
                    ("sort", "recent"),
                    ("base_query", filters.job_title or ""),
                ]
                if business_category:
                    params.append(("business_category[]", business_category))

                try:
                    resp = await client.get(AMAZON_SEARCH_API, params=params)
                    resp.raise_for_status()
                    payload: dict[str, Any] = resp.json()
                except httpx.HTTPError as exc:
                    if jobs:
                        is_complete = False
                        warnings.append(f"Pagination stopped at offset {offset}: {exc}")
                        break
                    raise AdapterRetrievalError(
                        f"Failed to fetch Amazon jobs at offset {offset}: {exc}"
                    ) from exc

                raw_jobs = payload.get("jobs")
                # Past offset 10,000 Amazon returns HTTP 200 with jobs=null and an error message
                if raw_jobs is None:
                    is_complete = False
                    warnings.append(
                        f"Amazon search stopped at offset {offset}: {payload.get('error', 'null jobs')}"
                    )
                    break

                if not raw_jobs:
                    break

                for raw in raw_jobs:
                    job_id = str(raw.get("id_icims") or raw.get("id") or "")
                    if not job_id or job_id in seen_ids:
                        continue
                    seen_ids.add(job_id)

                    title = (raw.get("title") or "").strip()
                    job_path = raw.get("job_path") or ""
                    job_url = f"{AMAZON_JOB_BASE}{job_path}" if job_path.startswith("/") else job_path
                    location = raw.get("normalized_location") or raw.get("location")

                    jobs.append(
                        NormalizedJob(
                            job_id=job_id,
                            company_id=company.id,
                            title=title,
                            description=_build_full_description(raw),  # Already complete in Stage 1!
                            location=location,
                            employment_type=_map_employment_type(raw.get("job_schedule_type"), title),
                            department=raw.get("job_category") or raw.get("business_category"),
                            job_url=job_url,
                            posted_at=_parse_posted_date(raw.get("posted_date")),
                            source=self.adapter_id,
                        )
                    )

                total_hits = int(payload.get("hits") or 0)
                if len(raw_jobs) < page_size or (offset + len(raw_jobs)) >= total_hits:
                    break

                # If we reached our page guardrail and Amazon still has more pages
                if page_idx == max_pages - 1 and total_hits > (offset + len(raw_jobs)):
                    is_complete = False
                    warnings.append(
                        f"Amazon reported {total_hits}+ matches; stopped at {max_pages} pages "
                        f"({len(jobs)} jobs). Narrow your job title filter for complete results."
                    )

        return AdapterFetchResult(jobs=jobs, is_complete=is_complete, warnings=warnings)

    async def fetch_job_details(
        self,
        company: Company,
        jobs: list[NormalizedJob],
    ) -> AdapterFetchResult:
        # Amazon's search.json already returns full description + qualifications in Stage 1.
        return AdapterFetchResult(jobs=jobs, is_complete=True)
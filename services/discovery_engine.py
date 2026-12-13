import re
from typing import Literal
from pydantic import BaseModel, Field

from core.schemas import Company, EmploymentType, NormalizedJob, SearchFilters
from scraping.registry import get_adapter

# Geographic alias normalization (harmless city-name equivalents, not semantic expansion)
LOCATION_ALIASES: dict[str, set[str]] = {
    "bengaluru": {"bengaluru", "bangalore"},
    "bangalore": {"bengaluru", "bangalore"},
    "gurugram": {"gurugram", "gurgaon"},
    "gurgaon": {"gurugram", "gurgaon"},
    "mumbai": {"mumbai", "bombay"},
    "bombay": {"mumbai", "bombay"},
    "chennai": {"chennai", "madras"},
    "kolkata": {"kolkata", "calcutta"},
    "san francisco": {"san francisco", "sf"},
    "sf": {"san francisco", "sf"},
    "new york": {"new york", "nyc", "new york city"},
    "nyc": {"new york", "nyc", "new york city"},
}

# Conservative regexes for years of experience inside job descriptions
_EXP_RANGE_RE = re.compile(
    r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\+?\s*years?\s+(?:of\s+)?(?:[\w/,]+\s+){0,4}experience\b",
    flags=re.IGNORECASE,
)
_EXP_MIN_RE = re.compile(
    r"\b(?:at least\s+|minimum(?:\s+of)?\s+)?(\d{1,2})\+?\s*years?\s+(?:of\s+)?(?:[\w/,]+\s+){0,4}experience\b",
    flags=re.IGNORECASE,
)


class DiscoveryResult(BaseModel):
    jobs: list[NormalizedJob]
    status: Literal["COMPLETE", "PARTIAL"] = "COMPLETE"
    total_listed: int = 0
    total_after_stage1: int = 0
    warnings: list[str] = Field(default_factory=list)


def _norm(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip().lower()


def _matches_title(job: NormalizedJob, requested_title: str | None) -> bool:
    if not requested_title:
        return True
    return _norm(requested_title) in _norm(job.title)


def _matches_location(job: NormalizedJob, requested_location: str | None) -> bool:
    if not requested_location:
        return True
    job_loc = _norm(job.location)
    if not job_loc:
        return False

    req = _norm(requested_location)
    variants = LOCATION_ALIASES.get(req, {req})
    return any(variant in job_loc for variant in variants)


def _matches_employment_type(
    job: NormalizedJob,
    requested_type: EmploymentType | None,
) -> bool:
    if not requested_type:
        return True
    if job.employment_type == EmploymentType.UNKNOWN:
        # Never fabricate data; for non-full-time roles, unknown means excluded.
        # For FULL_TIME, many ATS feeds omit this field, so we only exclude known mismatches.
        return requested_type == EmploymentType.FULL_TIME
    return job.employment_type == requested_type


def _extract_experience(description: str | None) -> tuple[int | None, int | None]:
    """Conservatively extract (min_years, max_years) if explicitly stated."""
    if not description:
        return None, None

    range_match = _EXP_RANGE_RE.search(description)
    if range_match:
        low, high = int(range_match.group(1)), int(range_match.group(2))
        if 0 <= low <= high <= 25:
            return low, high

    min_match = _EXP_MIN_RE.search(description)
    if min_match:
        low = int(min_match.group(1))
        if 0 <= low <= 25:
            return low, None

    return None, None


def _matches_experience(
    job: NormalizedJob,
    req_min: int | None,
    req_max: int | None,
    exclude_unspecified: bool = False,
) -> bool:
    if req_min is None and req_max is None:
        return True

    # If experience could not be determined from the source
    if job.experience_min is None and job.experience_max is None:
        return not exclude_unspecified

    # Range overlap check
    if req_max is not None and job.experience_min is not None:
        if job.experience_min > req_max:
            return False
    if req_min is not None and job.experience_max is not None:
        if job.experience_max < req_min:
            return False
    return True


class JobDiscoveryEngine:
    """Component 2: Runs 2-stage live job discovery, normalization, and strict filtering."""

    def __init__(
        self,
        max_detail_fetches: int = 50,
        exclude_unspecified_experience: bool = False,
    ):
        self.max_detail_fetches = max_detail_fetches
        self.exclude_unspecified_experience = exclude_unspecified_experience

    async def discover_jobs(
        self,
        company: Company,
        filters: SearchFilters,
    ) -> DiscoveryResult:
        adapter = get_adapter(company.scraper_config.adapter_id)
        warnings: list[str] = []
        is_complete = True

        # --- STAGE 1: Fetch all paginated listing summaries ---
        stage1 = await adapter.fetch_job_listings(company, filters)
        total_listed = len(stage1.jobs)
        if not stage1.is_complete:
            is_complete = False
            warnings.extend(stage1.warnings)

        # Apply strict listing-level filters BEFORE fetching full descriptions
        stage1_filtered = [
            job
            for job in stage1.jobs
            if _matches_title(job, filters.job_title)
            and _matches_location(job, filters.location)
            and _matches_employment_type(job, filters.employment_type)
        ]
        total_after_stage1 = len(stage1_filtered)

        if not stage1_filtered:
            return DiscoveryResult(
                jobs=[],
                status="COMPLETE" if is_complete else "PARTIAL",
                total_listed=total_listed,
                total_after_stage1=0,
                warnings=warnings,
            )

        # Guardrail for synchronous runtime if user submitted a very broad/empty filter
        jobs_to_enrich = stage1_filtered
        if len(stage1_filtered) > self.max_detail_fetches:
            jobs_to_enrich = stage1_filtered[: self.max_detail_fetches]
            is_complete = False
            warnings.append(
                f"Matched {len(stage1_filtered)} jobs; capped full description retrieval "
                f"at {self.max_detail_fetches} jobs. Add stricter filters for complete results."
            )

        # --- STAGE 2: Fetch full descriptions ONLY for surviving jobs ---
        stage2 = await adapter.fetch_job_details(company, jobs_to_enrich)
        if not stage2.is_complete:
            is_complete = False
            warnings.extend(stage2.warnings)

        # Populate experience conservatively (if missing) & apply experience filter
        final_jobs: list[NormalizedJob] = []
        for job in stage2.jobs:
            if job.experience_min is None and job.experience_max is None:
                exp_min, exp_max = _extract_experience(job.description)
                if exp_min is not None or exp_max is not None:
                    job = job.model_copy(
                        update={"experience_min": exp_min, "experience_max": exp_max}
                    )

            if _matches_experience(
                job,
                filters.experience_min,
                filters.experience_max,
                exclude_unspecified=self.exclude_unspecified_experience,
            ):
                final_jobs.append(job)

        return DiscoveryResult(
            jobs=final_jobs,
            status="COMPLETE" if is_complete else "PARTIAL",
            total_listed=total_listed,
            total_after_stage1=total_after_stage1,
            warnings=warnings,
        )
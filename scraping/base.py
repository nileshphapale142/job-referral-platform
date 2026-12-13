from abc import ABC, abstractmethod
from pydantic import BaseModel, Field

from core.schemas import Company, NormalizedJob, SearchFilters


class AdapterError(Exception):
    """Base exception for adapter failures."""


class AdapterConfigError(AdapterError):
    """Raised when company scraper settings are missing or invalid."""


class AdapterRetrievalError(AdapterError):
    """Raised when the external careers portal cannot be reached or fails."""


class AdapterNotFoundError(AdapterError):
    """Raised when an adapter_id is not registered in the codebase."""


class AdapterFetchResult(BaseModel):
    jobs: list[NormalizedJob]
    is_complete: bool = True
    warnings: list[str] = Field(default_factory=list)


class BaseJobScraperAdapter(ABC):
    """Common contract for all ATS and custom company adapters.

    Uses a 2-stage flow:
      1. fetch_job_listings(): Retrieve all paginated job summaries (fast).
      2. fetch_job_details(): Fetch full descriptions ONLY for jobs that
         survive Stage 1 filtering.
    """

    adapter_id: str

    @abstractmethod
    async def fetch_job_listings(
        self,
        company: Company,
        filters: SearchFilters,
    ) -> AdapterFetchResult:
        """Fetch all matching job summaries from the source."""

    @abstractmethod
    async def fetch_job_details(
        self,
        company: Company,
        jobs: list[NormalizedJob],
    ) -> AdapterFetchResult:
        """Populate full descriptions for the given jobs.

        Adapters whose listing endpoint already returns full descriptions
        can simply return AdapterFetchResult(jobs=jobs, is_complete=True).
        """
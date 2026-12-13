from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class CompanyStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class EmploymentType(str, Enum):
    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACT = "CONTRACT"
    INTERNSHIP = "INTERNSHIP"
    UNKNOWN = "UNKNOWN"


# --- Persistent Reference Data Models (Temporary in-memory for now) ---

class CompanyScraperConfig(BaseModel):
    adapter_id: str                     # e.g. "greenhouse", "lever", "mock"
    ats_type: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)  # e.g. {"board_token": "stripe"}


class Company(BaseModel):
    id: str
    name: str
    domain: str
    careers_url: str
    status: CompanyStatus = CompanyStatus.ACTIVE
    scraper_config: CompanyScraperConfig


class Person(BaseModel):
    id: str
    company_id: str
    name: str
    designation: str
    linkedin_url: str
    is_active: bool = True


# --- Transient Runtime Models (Never persisted) ---

class SearchFilters(BaseModel):
    job_title: str | None = None
    location: str | None = None
    experience_min: int | None = None
    experience_max: int | None = None
    employment_type: EmploymentType | None = None


class NormalizedJob(BaseModel):
    job_id: str
    company_id: str
    title: str
    description: str | None = None      # None after Stage 1 if portal needs detail fetch
    location: str | None = None
    employment_type: EmploymentType = EmploymentType.UNKNOWN
    experience_min: int | None = None
    experience_max: int | None = None
    department: str | None = None
    job_url: str
    posted_at: datetime | None = None
    source: str                         # Adapter/ATS identifier


class ReferralCandidate(BaseModel):
    person_id: str
    name: str
    designation: str
    linkedin_url: str
    relevance_score: float              # Useful for debugging/ranking in script phase


class EnrichedJob(NormalizedJob):
    referral_candidates: list[ReferralCandidate] = Field(default_factory=list)


class SearchResult(BaseModel):
    company_id: str
    company_name: str
    status: str = "COMPLETE"            # COMPLETE | PARTIAL | FAILED
    total_jobs: int
    jobs: list[EnrichedJob]
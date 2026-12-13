import argparse
import asyncio
import json

from core.schemas import EmploymentType, SearchFilters, SearchResult
from data.store import get_active_company, get_active_people
from scraping.base import AdapterError
from services.discovery_engine import JobDiscoveryEngine
from services.matching_engine import ReferralMatchingEngine


async def execute_search(
    company_id: str,
    filters: SearchFilters,
    candidate_limit: int = 10,
) -> SearchResult:
    """Core search orchestration (reusable directly inside FastAPI later)."""
    company = get_active_company(company_id)
    if not company:
        raise ValueError(f"Company '{company_id}' does not exist or is not ACTIVE.")

    discovery_engine = JobDiscoveryEngine()
    matching_engine = ReferralMatchingEngine(candidate_limit=candidate_limit)

    # 1. Live 2-stage job discovery
    discovery = await discovery_engine.discover_jobs(company, filters)

    # 2. Fetch curated employees & match dynamically per job
    people = get_active_people(company.id)
    enriched_jobs = matching_engine.match_jobs(discovery.jobs, people)

    return SearchResult(
        company_id=company.id,
        company_name=company.name,
        status=discovery.status,
        total_jobs=len(enriched_jobs),
        jobs=enriched_jobs,
    )


def _print_readable(result: SearchResult) -> None:
    print(f"\n=== {result.company_name} ({result.status}) — {result.total_jobs} matching jobs ===\n")
    if not result.jobs:
        print("No matching jobs found.")
        return

    for idx, job in enumerate(result.jobs, start=1):
        exp = f"{job.experience_min or '?'}-{job.experience_max or '+'} yrs" if (job.experience_min or job.experience_max) else "Not specified"
        print(f"{idx}. {job.title}")
        print(f"   Location: {job.location or 'N/A'} | Exp: {exp} | URL: {job.job_url}")
        if not job.referral_candidates:
            print("   Referral Candidates: None found in curated network for this role.")
        else:
            print("   Referral Candidates:")
            for c in job.referral_candidates:
                print(f"     - {c.name} ({c.designation}) [score={c.relevance_score}] -> {c.linkedin_url}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Company Job Discovery & Referral Matcher")
    parser.add_argument("--company", default="company_001", help="Company ID (default: company_001)")
    parser.add_argument("--title", default=None, help="Job title filter")
    parser.add_argument("--location", default=None, help="Location filter")
    parser.add_argument("--exp-min", type=int, default=None, help="Minimum experience")
    parser.add_argument("--exp-max", type=int, default=None, help="Maximum experience")
    parser.add_argument(
        "--type",
        dest="employment_type",
        choices=[e.value for e in EmploymentType],
        default=None,
        help="Employment type filter",
    )
    parser.add_argument("--limit", type=int, default=10, help="Max referral candidates per job")
    parser.add_argument("--json", action="store_true", help="Output raw JSON (API format)")
    args = parser.parse_args()

    filters = SearchFilters(
        job_title=args.title,
        location=args.location,
        experience_min=args.exp_min,
        experience_max=args.exp_max,
        employment_type=EmploymentType(args.employment_type) if args.employment_type else None,
    )

    try:
        result = asyncio.run(execute_search(args.company, filters, candidate_limit=args.limit))
    except (ValueError, AdapterError) as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(1)

    if args.json:
        print(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        _print_readable(result)


if __name__ == "__main__":
    main()
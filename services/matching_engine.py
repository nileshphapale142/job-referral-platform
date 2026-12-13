import re
from rapidfuzz import fuzz

from core.schemas import EnrichedJob, NormalizedJob, Person, ReferralCandidate

SENIORITY_WORDS = {
    "senior", "sr", "staff", "principal", "lead", "junior", "jr",
    "associate", "intern", "internship", "head", "vp", "chief",
    "i", "ii", "iii", "iv", "l3", "l4", "l5", "l6",
}

STOPWORDS = {
    "of", "the", "and", "in", "at", "for", "to", "a", "an", "on", "with", "by", "-", "&",
}

# Broad professional domain keywords for MVP matching with basic employee records
DOMAIN_KEYWORDS: dict[str, set[str]] = {
    "engineering": {
        "engineer", "engineering", "developer", "swe", "backend", "frontend",
        "fullstack", "full-stack", "software", "systems", "platform", "infrastructure",
        "mobile", "ios", "android", "architect", "sre", "devops", "tech", "technology",
    },
    "data": {
        "data", "analytics", "analyst", "bi", "etl", "warehouse", "insights",
        "scientist", "science", "ml", "machine", "ai", "llm",
    },
    "management": {
        "manager", "director", "head", "vp", "lead", "management", "em",
    },
    "product": {
        "product", "pm", "tpm", "program", "roadmap",
    },
    "design": {
        "design", "designer", "ux", "ui", "researcher", "creative", "brand",
    },
    "sales": {
        "sales", "account", "executive", "ae", "sdr", "bdr", "revenue",
        "partnerships", "commercial", "gtm", "solutions",
    },
    "finance": {
        "finance", "financial", "accounting", "accountant", "audit", "tax",
        "treasury", "fp&a", "controller",
    },
    "security": {
        "security", "infosec", "appsec", "cybersecurity", "compliance", "risk",
    },
    "marketing": {
        "marketing", "growth", "seo", "content", "communications", "pr",
    },
    "people": {
        "recruiter", "recruiting", "talent", "hr", "human", "people",
    },
}


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    tokens = re.findall(r"[a-z0-9#+&/-]+", text.lower())
    return {t for t in tokens if len(t) > 1 and t not in STOPWORDS}


def _strip_seniority(text: str) -> str:
    tokens = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in SENIORITY_WORDS and t not in STOPWORDS]
    return " ".join(tokens)


def _extract_domains(tokens: set[str]) -> set[str]:
    matched: set[str] = set()
    for domain, keywords in DOMAIN_KEYWORDS.items():
        if tokens & keywords:
            matched.add(domain)
    return matched


class ReferralMatchingEngine:
    """Component 3: Dynamically ranks curated company employees for each retrieved job."""

    def __init__(
        self,
        candidate_limit: int = 10,
        min_score_threshold: float = 0.25,
        w_title: float = 0.50,
        w_domain: float = 0.35,
        w_context: float = 0.15,
    ):
        self.candidate_limit = candidate_limit
        self.min_score_threshold = min_score_threshold
        self.w_title = w_title
        self.w_domain = w_domain
        self.w_context = w_context

    def _score_pair(
        self,
        job: NormalizedJob,
        job_clean_title: str,
        job_domains: set[str],
        job_context_tokens: set[str],
        person: Person,
    ) -> float:
        person_tokens = _tokenize(person.designation)
        person_clean = _strip_seniority(person.designation)
        person_domains = _extract_domains(person_tokens)

        # 1. Designation vs Job Title similarity (0.0 - 1.0)
        if person_clean and job_clean_title:
            set_sim = fuzz.token_set_ratio(person_clean, job_clean_title) / 100.0
            sort_sim = fuzz.token_sort_ratio(person_clean, job_clean_title) / 100.0
            title_score = (0.65 * set_sim) + (0.35 * sort_sim)
        else:
            title_score = 0.0

        # 2. Professional domain relevance (0.0 - 1.0)
        if person_domains and job_domains:
            overlap = person_domains & job_domains
            domain_score = len(overlap) / len(person_domains | job_domains)
        else:
            overlap = set()
            domain_score = 0.0

        # 3. Job description context overlap (0.0 - 1.0)
        core_person_tokens = person_tokens - SENIORITY_WORDS
        if core_person_tokens and job_context_tokens:
            hits = core_person_tokens & job_context_tokens
            context_score = len(hits) / len(core_person_tokens)
        else:
            context_score = 0.0

        raw_score = (
            (self.w_title * title_score)
            + (self.w_domain * domain_score)
            + (self.w_context * context_score)
        )

        # Penalize clear cross-domain mismatches (e.g., Salesperson vs Engineer)
        if person_domains and job_domains and not overlap:
            raw_score *= 0.25

        return round(min(max(raw_score, 0.0), 1.0), 4)

    def match_jobs(
        self,
        jobs: list[NormalizedJob],
        people: list[Person],
    ) -> list[EnrichedJob]:
        enriched_jobs: list[EnrichedJob] = []

        for job in jobs:
            job_clean_title = _strip_seniority(job.title)
            job_header_tokens = _tokenize(f"{job.title} {job.department or ''}")
            job_domains = _extract_domains(job_header_tokens)
            job_context_tokens = job_header_tokens | _tokenize(job.description)

            scored: list[ReferralCandidate] = []
            for person in people:
                score = self._score_pair(
                    job=job,
                    job_clean_title=job_clean_title,
                    job_domains=job_domains,
                    job_context_tokens=job_context_tokens,
                    person=person,
                )
                if score >= self.min_score_threshold:
                    scored.append(
                        ReferralCandidate(
                            person_id=person.id,
                            name=person.name,
                            designation=person.designation,
                            linkedin_url=person.linkedin_url,
                            relevance_score=score,
                        )
                    )

            # Deterministic sort: highest score first, then name, then person_id
            scored.sort(key=lambda c: (-c.relevance_score, c.name.lower(), c.person_id))

            enriched_jobs.append(
                EnrichedJob(
                    **job.model_dump(),
                    referral_candidates=scored[: self.candidate_limit],
                )
            )

        return enriched_jobs
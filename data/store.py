from core.schemas import Company, CompanyScraperConfig, CompanyStatus, Person

COMPANIES: dict[str, Company] = {
    "company_001": Company(
        id="company_001",
        name="Stripe",
        domain="stripe.com",
        careers_url="https://stripe.com/jobs",
        status=CompanyStatus.ACTIVE,
        scraper_config=CompanyScraperConfig(
            adapter_id="greenhouse",
            ats_type="greenhouse",
            settings={"board_token": "stripe"},
        ),
    ),
    "company_002": Company(
        id="company_002",
        name="Sigmoid",
        domain="sigmoid.com",
        careers_url="https://www.sigmoid.com/careers/",
        status=CompanyStatus.ACTIVE,
        scraper_config=CompanyScraperConfig(
            adapter_id="greenhouse",          # Reusing GreenhouseAdapter — zero new code!
            ats_type="greenhouse",
            settings={"board_token": "sigmoid"},
        ),
    ),
    "company_003": Company(
        id="company_003",
        name="Amazon Web Services (AWS)",
        domain="amazon.jobs",
        careers_url="https://www.amazon.jobs/",
        status=CompanyStatus.ACTIVE,
        scraper_config=CompanyScraperConfig(
            adapter_id="amazon_custom",       # Custom AmazonAdapter
            ats_type="custom",
            settings={
                "page_size": 100,
                "max_pages": 10,
                # Optional: uncomment next line to restrict strictly to AWS roles
                # "business_category": "amazon-web-services",
            },
        ),
    ),

}

PEOPLE: list[Person] = [
    Person(
        id="person_001",
        company_id="company_001",
        name="Aarav Sharma",
        designation="Senior Data Engineer",
        linkedin_url="https://linkedin.com/in/aarav-sharma-example",
    ),
    Person(
        id="person_002",
        company_id="company_001",
        name="Priya Nair",
        designation="Staff Backend Engineer",
        linkedin_url="https://linkedin.com/in/priya-nair-example",
    ),
    Person(
        id="person_003",
        company_id="company_001",
        name="Rohan Verma",
        designation="Data Platform Engineering Manager",
        linkedin_url="https://linkedin.com/in/rohan-verma-example",
    ),
    Person(
        id="person_004",
        company_id="company_001",
        name="Ananya Iyer",
        designation="Senior Product Designer",
        linkedin_url="https://linkedin.com/in/ananya-iyer-example",
    ),
    Person(
        id="person_005",
        company_id="company_001",
        name="Vikram Mehta",
        designation="Account Executive - Enterprise Sales",
        linkedin_url="https://linkedin.com/in/vikram-mehta-example",
    ),
    Person(
        id="person_101",
        company_id="company_002",
        name="Karthik Rao",
        designation="Lead Data Engineer",
        linkedin_url="https://linkedin.com/in/karthik-rao-example",
    ),
    Person(
        id="person_102",
        company_id="company_002",
        name="Sneha Kulkarni",
        designation="Senior Data Scientist",
        linkedin_url="https://linkedin.com/in/sneha-kulkarni-example",
    ),
    Person(
        id="person_103",
        company_id="company_002",
        name="Arjun Deshmukh",
        designation="DataOps / MLOps Engineer",
        linkedin_url="https://linkedin.com/in/arjun-deshmukh-example",
    ),
    # --- Amazon / AWS curated people ---
    Person(
        id="person_201",
        company_id="company_003",
        name="Neha Gupta",
        designation="Senior Software Development Engineer",
        linkedin_url="https://linkedin.com/in/neha-gupta-example",
    ),
    Person(
        id="person_202",
        company_id="company_003",
        name="Siddharth Joshi",
        designation="Data Engineer II",
        linkedin_url="https://linkedin.com/in/siddharth-joshi-example",
    ),
    Person(
        id="person_203",
        company_id="company_003",
        name="Meera Krishnan",
        designation="Solutions Architect",
        linkedin_url="https://linkedin.com/in/meera-krishnan-example",
    ),

]


def get_active_company(company_id: str) -> Company | None:
    company = COMPANIES.get(company_id)
    if company and company.status == CompanyStatus.ACTIVE:
        return company
    return None


def get_active_people(company_id: str) -> list[Person]:
    return [p for p in PEOPLE if p.company_id == company_id and p.is_active]
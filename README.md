# Company-Based Job Discovery & Curated Referral Platform

A modular Python platform that retrieves **live job openings** from a selected company's careers portal/ATS, applies **strict 2-stage filtering**, and dynamically ranks **curated referral candidates** from a centrally maintained employee network.

> **Core Principle:** Company-specific scraping discovery happens **once during onboarding** (as reusable Python adapters + config). User searches execute live, synchronously, and transiently—jobs and match scores are never persisted.

---

## Architecture Overview

```text
Select 1 Company + Filters
  → Resolve Registered Adapter (Code Registry) + Company Settings (Store/DB)
  → Stage 1: Fetch Paginated Job Summaries (Fast)
  → Filter Strictly on Metadata (Title, Location Aliases, Employment Type)
  → Stage 2: Fetch Full Job Descriptions ONLY for Matching Jobs (Async)
  → Extract & Filter Experience (Conservative, Never Fabricated)
  → Dynamically Score & Rank Company's Curated Employees (Weighted Relevance)
  → Return Enriched Jobs + Top N Referral Candidates (Default: 10)
```

### Project Structure

```text
job-referral-platform/
├── pyproject.toml                  # Dependencies & uv config (package = false)
├── uv.lock                         # Locked dependency versions
├── core/
│   └── schemas.py                  # Pydantic v2 contracts (Company, Person, Job, Filters, SearchResult)
├── data/
│   └── store.py                    # Reference store (Companies, Scraper Configs, Curated People)
├── scraping/
│   ├── base.py                     # 2-stage BaseJobScraperAdapter contract & error types
│   ├── registry.py                 # Code-level Adapter Registry (@register_adapter)
│   └── adapters/
│       ├── greenhouse.py           # Reusable ATS adapter (Greenhouse boards)
│       └── amazon.py               # Custom company adapter (amazon.jobs JSON API)
├── services/
│   ├── discovery_engine.py         # 2-stage live discovery, normalization, strict filtering
│   └── matching_engine.py          # Weighted job-to-person relevance scoring & ranking
└── run_search.py                   # CLI entrypoint & reusable execute_search() orchestrator
```

---

## 1. Setup & Usage

### Prerequisites
* Python 3.11+
* [`uv`](https://docs.astral.sh/uv/) installed

### Installation

```bash
uv sync
```

*(Ensure `pyproject.toml` includes `[tool.uv]` with `package = false` so `uv` does not try to build the app as a distributable library.)*

### Currently Onboarded Companies

| Company ID | Company | Adapter Used | Type |
|---|---|---|---|
| `company_001` | Stripe | `greenhouse` (`board_token="stripe"`) | Reusable ATS |
| `company_002` | Sigmoid | `greenhouse` (`board_token="sigmoid"`) | Reusable ATS (0 extra code) |
| `company_003` | Amazon Web Services (AWS) | `amazon_custom` | Custom Company Adapter |

### Running Searches (CLI)

```bash
# Search Stripe engineering jobs in Bengaluru
uv run python run_search.py --company company_001 --title "Engineer" --location "Bengaluru"

# Search Sigmoid data roles in Bengaluru
uv run python run_search.py --company company_002 --title "Data" --location "Bengaluru"

# Search Amazon Data Engineer roles in Bengaluru
uv run python run_search.py --company company_003 --title "Data Engineer" --location "Bengaluru"

# Filter by experience range & employment type, output raw API-style JSON
uv run python run_search.py \
  --company company_001 \
  --title "Engineer" \
  --location "Bengaluru" \
  --exp-min 4 \
  --exp-max 7 \
  --type FULL_TIME \
  --limit 10 \
  --json
```

### CLI Options

| Flag | Default | Description |
|---|---|---|
| `--company` | `company_001` | Active company ID from `data/store.py` |
| `--title` | `None` | Strict case-insensitive job title phrase filter (no semantic broadening) |
| `--location` | `None` | Location filter with city-alias normalization (`Bengaluru` ↔ `Bangalore`, `SF` ↔ `San Francisco`, etc.) |
| `--exp-min` | `None` | Minimum years of experience |
| `--exp-max` | `None` | Maximum years of experience |
| `--type` | `None` | `FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERNSHIP`, or `UNKNOWN` |
| `--limit` | `10` | Max referral candidates returned per job |
| `--json` | `False` | Print raw JSON matching the future REST API response format |

### Tuning Matching Weights
Matching is configured in `services/matching_engine.py` (`ReferralMatchingEngine`):
* `w_title = 0.50` — Designation vs. Job Title similarity (seniority-stripped `RapidFuzz`)
* `w_domain = 0.35` — Professional domain overlap (`engineering`, `data`, `management`, `sales`, `design`, etc., with cross-domain mismatch penalty)
* `w_context = 0.15` — Employee role tokens found in full job description
* `min_score_threshold = 0.25` — Drops irrelevant contacts so jobs show `[]` rather than noisy matches

---

## 2. How to Extend to Multiple Companies

Always follow **Reuse Before Customization**:

### Case A: Company Uses an Already-Supported ATS (Zero New Code!)

For any company using **Greenhouse** (check if `https://boards-api.greenhouse.io/v1/boards/<token>/jobs` returns JSON):

1. Open `data/store.py`.
2. Add a new entry to `COMPANIES`:
   ```python
   "company_004": Company(
       id="company_004",
       name="Example Corp",
       domain="example.com",
       careers_url="https://example.com/careers",
       status=CompanyStatus.ACTIVE,
       scraper_config=CompanyScraperConfig(
           adapter_id="greenhouse",
           ats_type="greenhouse",
           settings={"board_token": "examplecorp"},
       ),
   ),
   ```
3. Add curated employees for `"company_004"` in `PEOPLE`.
4. Run immediately:
   ```bash
   uv run python run_search.py --company company_004 --title "Data Engineer"
   ```

---

### Case B: Company Uses a New ATS (Lever, Workday, Ashby, SmartRecruiters) or Custom Portal

Follow this 4-step checklist:

1. **Inspect the Careers Page (Browser DevTools → Network → Fetch/XHR):**
   * Prefer public JSON endpoints / ATS APIs over HTML scraping.
   * Identify pagination (`page`, `offset`, `cursor`), native filters, and whether full descriptions come in the listing call or require a second per-job detail call.
2. **Create a new adapter file** in `scraping/adapters/<adapter_name>.py`:
   * Subclass `BaseJobScraperAdapter` from `scraping/base.py`.
   * Decorate with `@register_adapter("<adapter_id>")`.
   * Implement `async def fetch_job_listings(company, filters) -> AdapterFetchResult`.
   * Implement `async def fetch_job_details(company, jobs) -> AdapterFetchResult` (return immediately as a no-op if Stage 1 already returned full descriptions; otherwise use `asyncio.Semaphore(5)`).
   * Never invent missing fields (`None` / `EmploymentType.UNKNOWN`).
   * If pagination is capped or partially fails, return `is_complete=False` with clear `warnings`.
3. **Register the import** in `scraping/registry.py` inside `get_adapter()`:
   ```python
   import scraping.adapters.<adapter_name>  # noqa: F401
   ```
4. **Add the company config & curated people** in `data/store.py` and test via `run_search.py`.

> **Tip for Scaling Your Company CSV:** Building just **3 more reusable ATS adapters**—**Workday**, **Lever**, and **SmartRecruiters** (or **Ashby**)—will let you onboard a large percentage of enterprise and tech companies with config only.

---

## 3. AI Prompt to Onboard & Generate Adapters for New Companies

Copy and paste the prompt below into **Claude, ChatGPT, Gemini, or Cursor** whenever you want to onboard a new company from your list. Fill in the `[BRACKETED]` placeholders:

```text
You are helping me extend my Python "Company-Based Job Discovery & Curated Referral Platform".

### Target Company to Onboard
- Company Name: [COMPANY_NAME]
- Careers Page URL: [CAREERS_PAGE_URL]
- Optional API/Network Info (if I inspected DevTools): [PASTE_ENDPOINT_OR_JSON_SAMPLE_OR_LEAVE_BLANK]

### Existing Architecture & Rules (MUST FOLLOW STRICTLY)
1. Reuse Before Customization:
   - First check if this company already uses an ATS I have an adapter for:
     * `greenhouse` (settings: `{"board_token": "..."}`)
     * `amazon_custom` (settings: `{"page_size": 100, "max_pages": 10}`)
   - If it uses an existing adapter, DO NOT write a new adapter—only give me the `Company` config for `data/store.py`.
   - If it uses a reusable ATS I don't have yet (e.g., Workday, Lever, Ashby, SmartRecruiters, SuccessFactors), build a REUSABLE ATS adapter (parameterized via `company.scraper_config.settings`, not hardcoded to one company).
   - Otherwise, build a custom company adapter (`<company>_custom`).

2. Preferred Retrieval Order (respect ToS & public access):
   1) Public structured JSON API / ATS feed
   2) Permitted public HTML extraction (`httpx` + lightweight parsing)
   3) Avoid headless browsers unless strictly unavoidable (warn me if JS rendering is required)

3. Exact Python Contract to Implement:
   - Python 3.12+, async `httpx.AsyncClient` with explicit timeouts.
   - Subclass `BaseJobScraperAdapter` from `scraping.base` and decorate with `@register_adapter("<adapter_id>")`.
   - Implement TWO async methods:
     * `async def fetch_job_listings(self, company: Company, filters: SearchFilters) -> AdapterFetchResult`
       - Handle pagination internally with a configurable `max_pages` guardrail in `settings`.
       - Map fields into `NormalizedJob` (`job_id`, `company_id`, `title`, `description`, `location`, `employment_type`, `experience_min`, `experience_max`, `department`, `job_url`, `posted_at`, `source`).
       - Leave `description=None` if full descriptions require separate per-job HTTP requests.
     * `async def fetch_job_details(self, company: Company, jobs: list[NormalizedJob]) -> AdapterFetchResult`
       - If Stage 1 already populated `description`, return `AdapterFetchResult(jobs=jobs, is_complete=True)` as a no-op.
       - If per-job detail requests are required, fetch concurrently using `asyncio.Semaphore(5)` and clean HTML to plain text.
   - Honest Error & Partial Handling:
     * Never fabricate missing fields (keep `None` or `EmploymentType.UNKNOWN`).
     * Raise `AdapterConfigError` for missing settings and `AdapterRetrievalError` if initial retrieval fails.
     * If pagination hits a safety cap or some Stage 2 detail calls fail, set `is_complete=False` and include descriptive `warnings`.

### Required Output
Provide:
1. Short Onboarding Analysis (ATS/portal type, endpoint, pagination style, whether Stage 2 detail calls are needed, any quirks/limits).
2. Complete code for `scraping/adapters/<name>.py` (only if a new adapter is needed).
3. The 1-line import to add to `scraping/registry.py`.
4. The `Company` config snippet + 3 sample `Person` records to paste into `data/store.py`.
5. The exact `uv run python run_search.py ...` command to test it live.
```

---

## 4. How to Convert This Into a Web App (FastAPI + DB + Frontend)

Because `core/`, `scraping/`, `services/`, and `execute_search()` are completely decoupled from the CLI, converting this into a full web app requires **zero rewrites** of your scraping, filtering, or matching logic.

### Phase A: Add FastAPI & Runtime Protections (Backend API)

1. **Install web dependencies with `uv`:**
   ```bash
   uv add fastapi uvicorn cachetools slowapi
   ```

2. **Create `api/main.py` wrapping your existing `execute_search()`:**
   ```python
   from cachetools import TTLCache
   from fastapi import FastAPI, HTTPException, Request
   from fastapi.middleware.cors import CORSMiddleware
   from pydantic import BaseModel
   from slowapi import Limiter, _rate_limit_exceeded_handler
   from slowapi.errors import RateLimitExceeded
   from slowapi.util import get_remote_address

   from core.schemas import SearchFilters, SearchResult
   from data.store import COMPANIES, CompanyStatus, get_active_company
   from run_search import execute_search
   from scraping.base import AdapterConfigError, AdapterRetrievalError

   app = FastAPI(title="Job Discovery & Curated Referral API", version="1.0.0")

   # 1. Rate limiting (protects live external scraping from abuse)
   limiter = Limiter(key_func=get_remote_address)
   app.state.limiter = limiter
   app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

   # 2. CORS (allow your frontend origin in dev/prod)
   app.add_middleware(
       CORSMiddleware,
       allow_origins=["http://localhost:3000", "http://localhost:5173"],
       allow_methods=["GET", "POST"],
       allow_headers=["*"],
   )

   # 3. Short-lived in-memory TTL cache (10 min, max 100 queries — no persistent job DB)
   search_cache: TTLCache[str, SearchResult] = TTLCache(maxsize=100, ttl=600)


   class JobSearchRequest(BaseModel):
       company_id: str
       filters: SearchFilters = SearchFilters()
       candidate_limit: int = 10


   @app.get("/companies")
   def list_companies():
       """Return active supported companies (never expose scraper secrets)."""
       return [
           {"id": c.id, "name": c.name, "domain": c.domain, "careers_url": c.careers_url}
           for c in COMPANIES.values()
           if c.status == CompanyStatus.ACTIVE
       ]


   @app.get("/companies/{company_id}")
   def get_company(company_id: str):
       company = get_active_company(company_id)
       if not company:
           raise HTTPException(status_code=404, detail="Company not found or inactive.")
       return {
           "id": company.id,
           "name": company.name,
           "domain": company.domain,
           "careers_url": company.careers_url,
       }


   @app.post("/jobs/search", response_model=SearchResult)
   @limiter.limit("10/minute")
   async def search_jobs(request: Request, body: JobSearchRequest):
       cache_key = f"{body.company_id}:{body.candidate_limit}:{body.filters.model_dump_json()}"
       if cache_key in search_cache:
           return search_cache[cache_key]

       try:
           result = await execute_search(
               company_id=body.company_id,
               filters=body.filters,
               candidate_limit=body.candidate_limit,
           )
       except ValueError as exc:
           raise HTTPException(status_code=404, detail=str(exc)) from exc
       except AdapterConfigError as exc:
           raise HTTPException(status_code=500, detail=f"Scraper misconfigured: {exc}") from exc
       except AdapterRetrievalError as exc:
           raise HTTPException(status_code=502, detail=f"External portal unavailable: {exc}") from exc

       search_cache[cache_key] = result
       return result
   ```

3. **Run the API locally & inspect interactive Swagger docs:**
   ```bash
   uv run uvicorn api.main:app --reload
   ```
   Open `http://127.0.0.1:8000/docs` to test `GET /companies` and `POST /jobs/search` directly in your browser.

---

### Phase B: Replace `data/store.py` With a Real Database (SQLite → PostgreSQL)

When you have more than a few companies or hundreds of curated employees:

1. **Install SQLAlchemy & Alembic:**
   ```bash
   uv add sqlalchemy aiosqlite alembic      # Start with SQLite; add `asyncpg` for PostgreSQL
   ```
2. **Create 3 persistent tables** (matching HLD Section 9.3):
   * `companies` (`id`, `name`, `domain`, `careers_url`, `status`, `created_at`, `updated_at`)
   * `company_scraper_configs` (`id`, `company_id`, `adapter_id`, `ats_type`, `settings` JSON, `is_active`)
   * `people` (`id`, `company_id`, `name`, `designation`, `linkedin_url`, `is_active`, `updated_at`)
3. **Keep the same repository interface:**
   * Replace `get_active_company(company_id)` and `get_active_people(company_id)` with async DB queries returning your existing `Company` and `Person` Pydantic models.
   * Your `discovery_engine.py`, `matching_engine.py`, and all adapters stay **100% untouched**.
4. **Add a CSV import script (`scripts/import_people.py`)** to bulk-load companies and curated employee lists from spreadsheets.

---

### Phase C: Add a Frontend Web UI

Your frontend only needs **1 page** talking to **2 endpoints**:

1. **On page load:** Call `GET /companies` → populate a Company Selector dropdown.
2. **Search form:** Inputs for `job_title`, `location`, `experience_min`, `experience_max`, and `employment_type` + a **Search** button (with a loading spinner since live scraping takes ~1–5 seconds).
3. **On submit:** Call `POST /jobs/search` → render job cards:
   * **Left / Top:** Job title, location, experience, link to original posting (`job_url`), collapsible full description.
   * **Right / Bottom:** Ranked list of up to 10 referral candidates (`name`, `designation`, clickable `linkedin_url`), or a clean *"No relevant contacts in our curated network for this role"* empty state when `referral_candidates` is `[]`.
   * **Banner:** If `result.status == "PARTIAL"`, show a clear notice prompting the user to add stricter filters.

**Recommended Frontend Options:**
* **Fastest internal MVP (pure Python, ~1 hour):** **Streamlit** (`uv add streamlit`) calling `execute_search()` or your FastAPI server.
* **Production Web App:** **Next.js (React + TypeScript + Tailwind CSS)** or **Vite + React** deployed on Vercel/Netlify, pointing to your FastAPI backend.

---

### Phase D: Production & Deployment Checklist (Before Going Public)

* [ ] **Admin Security:** Protect any `/admin/*` endpoints (adding companies/people) behind an `X-Admin-API-Key` header or keep onboarding as CLI/DB scripts—never expose admin routes publicly.
* [ ] **Curated Network Privacy:** Keep rate limits strict on `POST /jobs/search` (and consider bot protection / Cloudflare Turnstile) so automated scrapers cannot harvest your curated people list via empty searches.
* [ ] **Expose `warnings` in `SearchResult`:** Add `warnings: list[str] = []` to `SearchResult` so the UI can explain partial results clearly.
* [ ] **Request Coalescing (Singleflight):** Deduplicate simultaneous live scrapes for the exact same company/query so concurrent users share one outbound ATS call.
* [ ] **Deployment:** Host FastAPI on **Render / Railway / Fly.io / AWS ECS** with a managed **PostgreSQL** database (Neon / Supabase / RDS).
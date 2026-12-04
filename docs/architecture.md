# Architecture

## Pipeline Overview

```mermaid
flowchart LR
    JS["JobStreet / LinkedIn / Maukerja"] --> SCR["src/scraper (scripts/collect_data.py)"]
    SCR -->|"Bulk INSERT JSONB"| RAW[("PostgreSQL: raw_postings")]
    RAW --> PROC["src/processing (scripts/process_raw.py)"]
    PROC -->|"Regex + spaCy + Normalization"| FACT[("PostgreSQL: Star Schema")]
    FACT --> ANA["src/analytics (SQL Queries & Gap Engine)"]
    ANA --> UI["src/dashboard (Streamlit UI)"]
    COM["src/common (DATABASE_URL, settings.ini, Skill Taxonomy)"] -.-> SCR
    COM -.-> PROC
    COM -.-> ANA
    COM -.-> UI
```

## Independent Subsystems

1. **Scraping (`src/scraper/` + `scripts/collect_data.py`)**
   - Concurrently scrapes Malaysian ICT job portals with async Playwright (`scrape_jobstreet.py`, `scrape_linkedin.py`, `scrape_maukerja.py`).
   - Fetches existing `(source, source_posting_id)` keys from `raw_postings`, deduplicates in memory, and inserts new rows in a single PostgreSQL `UNNEST` batch query.
   - Runtime browser/rate-limit parameters come from `configs/settings.ini`; database credentials come solely from `DATABASE_URL`.

2. **Processing (`src/processing/` + `scripts/process_raw.py`)**
   - Polls `raw_postings` where `processed = FALSE`.
   - Filters non-ICT titles, strips HTML/boilerplate, normalizes job titles, companies, Malaysian cities/states, role categories, seniority, employment types, monthly MYR salaries, and posted dates.
   - Extracts canonical ICT skills using deterministic regex rules plus spaCy `PhraseMatcher`, then upserts dimensions and facts via `AnalyticsLoader`.

3. **Analytics & Dashboard (`src/analytics/` + `src/dashboard/` + `scripts/run_dashboard.py`)**
   - `src/analytics/` executes parameterized SQL queries (`queries/`), manages academic programme syllabi (`curriculum_syllabus.py`), and computes curriculum gaps and personal skill-match thresholds (`gap_match/`).
   - `src/dashboard/` renders two views (**Academic Planner** and **Job Seeker**) using `streamlit_app.py`, sidebar filters (`modules/sidebar_filters.py`), customizable grid layout (`modules/layout_manager.py`), and lazy-loaded widgets (`widgets/`).

## Dependency Rules

- `src/common/` holds only stdlib + `psycopg` utilities (`config.py`, `db.py`, `skill_taxonomy.py`).
- `scraper`, `processing`, and `analytics`/`dashboard` never import one another, allowing each stage to be packaged, tested, and scheduled independently from the same repository.

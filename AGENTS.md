# AGENTS.md — `ict-labour-intelligence`

Guidance for AI coding agents and contributors working on the **Automated Web-Scraping Pipeline and Analytics Dashboard for ICT Labour Market Intelligence**.

---

## 1. Project Overview & Architecture

`ict-labour-intelligence` collects Malaysian ICT job postings, normalizes and extracts skills into a PostgreSQL star schema, and serves an interactive Streamlit analytics dashboard for **Academic Planners** (curriculum gap analysis) and **Job Seekers** (skill matching, salary ranges, role comparisons, and hiring trends).

The repository is split into **three independently runnable subsystems** coordinated through PostgreSQL and a minimal shared `common` layer:

```
┌───────────────────────────┐       ┌───────────────────────────┐       ┌──────────────────────────────────┐
│  1. Scraping Subsystem    │       │  2. Processing Subsystem  │       │  3. Dashboard & Analytics        │
│  src/scraper/             │       │  src/processing/          │       │  src/analytics/ + src/dashboard/ │
│  scripts/collect_data.py  │       │  scripts/process_raw.py   │       │  scripts/run_dashboard.py        │
└─────────────┬─────────────┘       └─────────────┬─────────────┘       └────────────────┬─────────────────┘
              │ INSERT raw JSON                   │ ETL & NLP normalization              │ Parameterized SELECT /
              ▼                                   ▼                                      ▼ curriculum_skills CRUD
        ┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
        │                      PostgreSQL (configured via single DATABASE_URL env var)                    │
        │  raw_postings  ──►  postings_fact, companies, locations, role_categories, skills,               │
        │                     posting_skills, curriculum_skills                                           │
        └─────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                  ▲
                                                  │ Shared config, DB connection & skill taxonomy
                                      ┌───────────┴───────────┐
                                      │     src/common/       │
                                      │  (stdlib + psycopg)   │
                                      └───────────────────────┘
```

### Subsystem Independence
- **Scraping** (`src/scraper/` + `scripts/collect_data.py`): Runs async Playwright scrapers (JobStreet, LinkedIn, Maukerja) in parallel and bulk-inserts deduplicated payloads into `raw_postings`. Depends only on `common`, `playwright`, and `psycopg`.
- **Processing** (`src/processing/` + `scripts/process_raw.py`): Reads unprocessed `raw_postings`, strips HTML/boilerplate, filters non-ICT roles, normalizes metadata, extracts skills with Regex + spaCy `PhraseMatcher`, and loads normalized star-schema tables. Depends only on `common`, `psycopg`, and optional `spacy`.
- **Dashboard & Analytics** (`src/analytics/` + `src/dashboard/` + `scripts/run_dashboard.py`): Executes parameterized analytical queries, computes syllabus gaps and personal skill matches, and renders lazy-loaded Streamlit widgets. Depends only on `common`, `psycopg`, `pandas`, `altair`, `pydeck`, `openpyxl`, and `streamlit`.

### Database Credentials (`DATABASE_URL`)
- **Single source of truth**: All database connections use the `DATABASE_URL` environment variable (e.g., `postgresql://user:pass@host:5432/dbname?sslmode=require`), resolved lazily via `common.db.get_database_url()` / `common.db.get_connection()`.
- **Local development**: Store `DATABASE_URL` in the gitignored root `.env` file (created from `.env.example`). `src/common/config.py` loads `.env` via `os.environ.setdefault`, so real OS environment variables always take precedence.
- **Never** put database credentials in `configs/settings.ini`, Python source files, tests, or committed `.streamlit/secrets.toml`.

---

## 2. Folder Responsibilities

| Path | Responsibility |
|---|---|
| `src/common/` | Dependency-minimal shared primitives: `.env` & `settings.ini` loader (`config.py`), `DATABASE_URL` connection factory (`db.py`), and canonical ICT skill taxonomy (`skill_taxonomy.py`). |
| `src/scraper/` | Portal scrapers (`scrape_jobstreet.py`, `scrape_linkedin.py`, `scrape_maukerja.py`) and parallel batch collector (`collector.py`). |
| `src/processing/` | Raw-to-curated ETL pipeline (`pipeline.py`), HTML cleaning, title/location/company/salary/seniority/employment/date normalizers, Regex+spaCy skill extractor, and star-schema loader (`analytics_loader.py`). |
| `src/analytics/` | Parameterized SQL query builders (`db.py`, `queries/`), curriculum syllabus persistence/parsing (`curriculum_syllabus.py`), and gap/match computation (`gap_match/`). |
| `src/dashboard/` | Streamlit UI entrypoint (`streamlit_app.py`), sidebar filter & layout managers (`modules/`), and lazy-loaded visualization widgets (`widgets/`). |
| `scripts/` | Thin standalone CLI runners (`collect_data.py`, `process_raw.py`, `run_dashboard.py`) so each subsystem can run directly from the repo root. |
| `configs/` | Non-secret runtime configuration (`settings.ini`) and PostgreSQL schema dump (`schema.sql`). |
| `tests/` | Automated unit and Streamlit `AppTest` suites (`test_scraper.py`, `test_processing.py`, `test_dashboard_analytics.py`) plus static JSON test payloads (`tests/fixtures/`). |
| `docs/` | Detailed architecture (`architecture.md`) and database schema/setup documentation (`database.md`). |
| `.streamlit/` | Non-secret Streamlit project settings (`config.toml`). Never commit `.streamlit/secrets.toml`. |

---

## 3. Coding Conventions

### Python Style & Typing
- Target **Python 3.11+**. Start modules with `from __future__ import annotations`.
- Use explicit type annotations on all functions, methods, and module constants.
- Prefer immutable `@dataclass(frozen=True)` for value objects (`FilterCriteria`, `ExtractedSkill`, `SkillSpec`) and `pathlib.Path` over `os.path`.
- Do not configure root logging (`logging.basicConfig`) at module import time; configure logging only inside CLI `main()` functions.

### Strict Module Boundaries
- `src/common/` may only depend on the Python standard library and `psycopg`.
- `src/scraper/` may import `common` and `scraper` only — **never** `processing`, `analytics`, or `dashboard`.
- `src/processing/` may import `common` and `processing` only — **never** `scraper`, `analytics`, or `dashboard`.
- `src/analytics/` may import `common` and `analytics` only — **never** `scraper`, `processing`, or `dashboard`/`streamlit`.
- `src/dashboard/` may import `common`, `analytics`, and `dashboard` only — **never** `scraper` or `processing`.

### Database & Security
- Resolve connections exclusively through `common.db.get_connection(dsn)` / `common.db.get_database_url(dsn)`.
- Use parameterized SQL (`%s` placeholders with `psycopg` v3) for every user- or filter-supplied value. Never interpolate filter values directly into SQL strings.
- Keep SQL queries inside `src/scraper/`, `src/processing/`, and `src/analytics/` — never write raw SQL inside `src/dashboard/widgets/`.

### Streamlit UI Conventions
- Entrypoint is `src/dashboard/streamlit_app.py` (top-level execution without an `if __name__ == "__main__":` guard).
- Use `width="stretch"` or `width="content"` — **never** deprecated `use_container_width`.
- Prefer native Streamlit widgets and `.streamlit/config.toml` over custom HTML/CSS.
- Cache expensive database reads with `@st.cache_data(ttl=...)` and assign explicit, unique `key=` values to interactive widgets.
- Register new widgets in `src/dashboard/modules/layout_manager.py` under `dashboard.widgets.<module_name>` so they remain lazy-loaded.

---

## 4. Test & Run Commands

### Automated Tests
Use the project virtual environment (`.\venv\Scripts\python.exe` on Windows, `./venv/bin/python` on POSIX):

```powershell
# Full test suite (all subsystems)
.\venv\Scripts\python.exe -m unittest discover -s tests -v

# Independent subsystem test suites
.\venv\Scripts\python.exe -m unittest tests/test_scraper.py -v
.\venv\Scripts\python.exe -m unittest tests/test_processing.py -v
.\venv\Scripts\python.exe -m unittest tests/test_dashboard_analytics.py -v
```

### Independent Subsystem Execution
Ensure `DATABASE_URL` is exported in the environment or configured in the root `.env` file:

```powershell
# 1. Scraping subsystem
.\venv\Scripts\python.exe scripts/collect_data.py --config configs/settings.ini

# 2. Processing & NLP ETL subsystem
.\venv\Scripts\python.exe scripts/process_raw.py
# Optional maintenance flags: --backfill-titles, --backfill-locations, --backfill-companies, --reprocess-unloaded

# 3. Dashboard & Analytics subsystem
.\venv\Scripts\streamlit.exe run src/dashboard/streamlit_app.py
# Or via runner script:
.\venv\Scripts\python.exe scripts/run_dashboard.py
```

---

## 5. Banned Dependencies

Do **not** add the following packages or deprecated APIs without explicit architectural approval:

- **Alternative Scraping Frameworks**: `selenium`, `pyppeteer`, `scrapy` — use async `playwright` exclusively.
- **Legacy DB Drivers & ORMs**: `psycopg2`, `psycopg2-binary`, `sqlalchemy`, `alembic`, `peewee`, `tortoise-orm` — use `psycopg` (v3) with explicit parameterized SQL.
- **Heavy ML / LLM Frameworks**: `torch`, `tensorflow`, `keras`, `transformers`, `langchain`, `llama-index`, `openai` — skill extraction uses deterministic Regex + lightweight `spacy` `PhraseMatcher`.
- **Redundant Charting / Web UI Frameworks**: `matplotlib`, `seaborn`, `bokeh`, `dash`, `gradio`, `flask`, `django` — use native Streamlit components, `altair` (Vega-Lite), and `pydeck`.
- **Unnecessary Third-Party Streamlit Wrappers**: `streamlit-aggrid`, `streamlit-option-menu`, `streamlit-autorefresh`, `streamlit-keyup` — use native Streamlit commands (`st.dataframe`, `st.segmented_control`, `@st.fragment(run_every=...)`, `st.text_input`).
- **Deprecated Streamlit APIs**: `use_container_width`, `st.experimental_*`, `st.cache`, `st.components.v1.html`, `st.components.v1.iframe`.

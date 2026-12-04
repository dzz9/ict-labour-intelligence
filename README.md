# ICT Labour Market Intelligence — Local Installation Guide

Automated web-scraping pipeline, NLP/ETL normalization engine, and interactive Streamlit analytics dashboard for Malaysian ICT labour market intelligence.

## 1. Overview & Architecture

The repository is organized into **three independently runnable subsystems** under `src/` coordinated through PostgreSQL and a lightweight `src/common/` shared layer:

| Subsystem | Source Package | CLI Entrypoint | Purpose |
|---|---|---|---|
| **1. Scraping** | `src/scraper/` | `scripts/collect_data.py` | Concurrently scrapes Malaysian ICT postings (JobStreet, LinkedIn, Maukerja) via Playwright and bulk-inserts raw JSONB payloads into `raw_postings`. |
| **2. Processing** | `src/processing/` | `scripts/process_raw.py` | Cleans HTML, filters non-ICT roles, normalizes metadata, extracts skills with Regex + spaCy `PhraseMatcher`, and loads star-schema tables. |
| **3. Dashboard & Analytics** | `src/analytics/`, `src/dashboard/` | `scripts/run_dashboard.py` / `src/dashboard/streamlit_app.py` | Executes parameterized SQL aggregations, computes syllabus-gap and personal skill-match metrics, and serves the Streamlit UI. |
| **Shared Common** | `src/common/` | Imported by all subsystems | Loads `.env` (`DATABASE_URL`), non-secret `configs/settings.ini`, and the canonical `SKILL_TAXONOMY`. |

Additional project documentation:
- Architecture & data flow: [docs/architecture.md](docs/architecture.md)
- Database schema & `DATABASE_URL` reference: [docs/database.md](docs/database.md)
- Coding conventions, test commands & banned dependencies: [AGENTS.md](AGENTS.md)

---

## 2. System Prerequisites

Before installing locally, ensure the following software is available on your workstation:

| Requirement | Minimum / Tested Version | Verification Command |
|---|---|---|
| **Python** | Python 3.11+ (tested on 3.13) | `python --version` |
| **PostgreSQL** | PostgreSQL 15+ (schema dumped from PostgreSQL 18) with `psql` on `PATH` | `psql --version` |
| **Git** | Any recent 2.x release | `git --version` |
| **Disk Space** | ~1.5 GB free | Required for Python packages, Playwright Chromium, and spaCy `en_core_web_sm`. |
| **Network Access** | Required during setup & scraping | Required to install packages, download Chromium, and fetch job portal pages. |

---

## 3. Clone the Repository & Create a Virtual Environment

Clone the repository and navigate into the project root:

```bash
git clone <repository-url>
cd ict-labour-intelligence
```

Create and activate an isolated Python virtual environment named `venv`:

### Windows (PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, either enable local scripts once for your user account or invoke `.\venv\Scripts\python.exe` directly:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### macOS / Linux (Bash / Zsh)

```bash
python3 -m venv venv
source venv/bin/activate
```

---

## 4. Install Python Dependencies

Upgrade `pip` first, then choose either the **Full Local Environment** (recommended for local development across all subsystems) or a **Subsystem-Only Installation** using `pyproject.toml` extras.

### Option A: Full Local Environment (All Subsystems)

```powershell
# Windows PowerShell (with venv activated)
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install --no-build-isolation --no-deps -e .
```

```bash
# macOS / Linux (with venv activated)
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install --no-build-isolation --no-deps -e .
```

Note: `requirements.txt` pins the verified local dependency set including `en_core_web_sm`. Installing `-e .` registers `src/` packages (`common`, `scraper`, `processing`, `analytics`, `dashboard`) and CLI entrypoints (`ict-collect`, `ict-process`) in your virtual environment.

### Option B: Subsystem-Only Installation (Modular Extras)

Because the subsystems are decoupled, you can install only the dependencies needed for one stage:

```bash
# 1. Scraping subsystem only (Playwright + psycopg)
pip install -e ".[scraper]"

# 2. Processing & NLP subsystem only (spaCy + psycopg)
pip install -e ".[processing]"

# 3. Dashboard & Analytics subsystem only (Streamlit + Altair + PyDeck + pandas + openpyxl + psycopg)
pip install -e ".[dashboard]"

# Or all subsystems via pyproject.toml extras
pip install -e ".[all]"
```

---

## 5. Install Browser & NLP Runtime Assets

### 5.1 Playwright Chromium Binary (Required for Scraping)

Install the Chromium browser managed by Playwright:

```bash
playwright install chromium
```

On Linux desktops or WSL, also install required OS-level browser libraries:

```bash
playwright install-deps chromium
```

### 5.2 spaCy English Language Model (Required for Processing NLP)

If you installed via `requirements.txt`, `en_core_web_sm` is already included. If you installed via `pyproject.toml` extras (`.[processing]`), download the model explicitly:

```bash
python -m spacy download en_core_web_sm
```

Verify the model loads cleanly:

```bash
python -c "import spacy; nlp = spacy.load('en_core_web_sm'); print('spaCy model OK:', nlp.meta['name'], nlp.meta['version'])"
```

If `en_core_web_sm` is unavailable, `SkillExtractor` falls back to `spacy.blank("en")` tokenization and regex rules, but installing `en_core_web_sm` is strongly recommended for lemmatized phrase matching.

---

## 6. Local PostgreSQL Database Setup & Schema Initialization

### 6.1 Start Your Local PostgreSQL Service

Ensure PostgreSQL is running on `localhost:5432`:
- **Windows**: Open `Services` (`services.msc`) and verify `postgresql-x64-18` (or your installed version) is **Running**.
- **macOS (Homebrew)**: `brew services start postgresql@18`
- **Ubuntu / Debian**: `sudo systemctl start postgresql`

### 6.2 Create the Local Database

Create a dedicated database named `ict_labour_intelligence` (replace `<pg_user>` with your local superuser, typically `postgres`):

```bash
psql -U postgres -h localhost -p 5432 -c "CREATE DATABASE ict_labour_intelligence;"
```

### 6.3 Apply the Database Schema

Load the canonical star-schema DDL from `configs/schema.sql` using `psql`:

#### Windows (PowerShell)

```powershell
psql "postgresql://postgres:<your_password>@localhost:5432/ict_labour_intelligence" -f configs/schema.sql
```

#### macOS / Linux (Bash / Zsh)

```bash
psql "postgresql://postgres:<your_password>@localhost:5432/ict_labour_intelligence" -f configs/schema.sql
```

Note: `configs/schema.sql` is a PostgreSQL 18 `pg_dump` script containing `psql` meta-commands (`\restrict` / `\unrestrict`). Apply it with `psql` rather than executing it through a raw Python cursor.

This creates the 8 core tables:
- **Staging**: `raw_postings`
- **Fact & Bridge**: `postings_fact`, `posting_skills`
- **Dimensions**: `companies`, `locations`, `role_categories`, `skills`
- **Academic Curriculum**: `curriculum_skills`

---

## 7. Configure Environment Variables (`.env`) & Runtime Settings

### 7.1 Configure `DATABASE_URL` in `.env`

All database connections across scraping, processing, and analytics use a single `DATABASE_URL` environment variable. Never put database credentials in `configs/settings.ini` or commit `.env` to Git.

Copy the template file `.env.example` to `.env` (which is gitignored):

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Open `.env` and set your local PostgreSQL connection URI:

```env
DATABASE_URL=postgresql://postgres:<your_password>@localhost:5432/ict_labour_intelligence
```

Important notes on `DATABASE_URL`:
- **Special characters in passwords**: Percent-encode reserved URI characters (for example, `@` → `%40`, `%` → `%25`, `#` → `%23`).
- **TLS / Remote PostgreSQL**: When connecting to managed or remote PostgreSQL instances, append `?sslmode=require` (e.g., `postgresql://user:pass@host:5432/dbname?sslmode=require`).
- **Precedence**: `src/common/config.py` loads `.env` via `os.environ.setdefault`, so an exported OS environment variable `DATABASE_URL` always overrides `.env`.

### 7.2 Non-Secret Runtime Configuration (`configs/settings.ini` & `.streamlit/config.toml`)

- `configs/settings.ini` controls non-secret runtime behavior:
  - `[scraper]`, `[jobstreet]`, `[linkedin]`, `[maukerja]`: headless browser mode, `User-Agent`, locale, rate-limit delays, target URLs, and page/scroll limits.
  - `[processing]`: `spacy_model` (`en_core_web_sm`) and `log_level` (`INFO`).
  - `[dashboard]`: `filter_cache_ttl` (seconds) and `well_matched_threshold_pct` (`80.0`).
- `.streamlit/config.toml` stores non-secret Streamlit UI/server defaults (`gatherUsageStats = false`).

---

## 8. Verify the Local Installation

### 8.1 Test Database Connectivity

Confirm Python resolves `DATABASE_URL` and connects to your local PostgreSQL database:

```bash
python -c "from common.db import get_connection; conn = get_connection(); cur = conn.cursor(); cur.execute('SELECT current_database(), COUNT(*) FROM information_schema.tables WHERE table_schema = \'public\''); print('Connected:', cur.fetchone()); conn.close()"
```

### 8.2 Run the Automated Test Suite

Run all 45 unit and Streamlit `AppTest` UI tests across the repository:

```powershell
# Windows PowerShell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

```bash
# macOS / Linux
python -m unittest discover -s tests -v
```

You can also verify each subsystem independently:

```bash
python -m unittest tests/test_scraper.py -v
python -m unittest tests/test_processing.py -v
python -m unittest tests/test_dashboard_analytics.py -v
```

---

## 9. Run Each Subsystem Locally

Each stage can be executed independently from the repository root once `.env` is configured.

### 9.1 Data Collection (Scraping Subsystem)

Scrapes Malaysian ICT postings concurrently from JobStreet, LinkedIn, and Maukerja and bulk-inserts new payloads into `raw_postings`:

```bash
python scripts/collect_data.py --config configs/settings.ini
# Or via installed console script:
ict-collect --config configs/settings.ini
```

### 9.2 Data Processing (ETL & NLP Subsystem)

Processes unprocessed `raw_postings` rows, extracts skills, normalizes metadata, and loads `postings_fact`, `posting_skills`, and dimension tables:

```bash
python scripts/process_raw.py
# Or via installed console script:
ict-process
```

Optional maintenance and backfill flags:

```bash
python scripts/process_raw.py --reprocess-unloaded
python scripts/process_raw.py --backfill-titles
python scripts/process_raw.py --backfill-locations
python scripts/process_raw.py --backfill-companies
```

### 9.3 Analytics Dashboard (Streamlit Subsystem)

Launches the interactive Academic Planner and Job Seeker dashboard at `http://localhost:8501`:

```bash
streamlit run src/dashboard/streamlit_app.py
# Or via the runner script:
python scripts/run_dashboard.py
```

---

## 10. Troubleshooting Local Setup

| Symptom / Error | Likely Cause | Resolution |
|---|---|---|
| `RuntimeError: DATABASE_URL environment variable is not set` | Missing `.env` file or `DATABASE_URL` not exported. | Copy `.env.example` to `.env` at the project root and set `DATABASE_URL`, or export `DATABASE_URL` in your shell. |
| `psycopg.OperationalError: connection refused` | Local PostgreSQL service is stopped or running on a different port. | Start PostgreSQL (`services.msc` / `brew services` / `systemctl`) and verify host/port (`localhost:5432`) and credentials in `.env`. |
| `Executable doesn't exist` (Playwright) | Chromium browser binary was not downloaded after `pip install`. | Run `playwright install chromium` inside the active virtual environment. |
| `spaCy model 'en_core_web_sm' not found` | Installed via `pyproject.toml` extras without downloading the model. | Run `python -m spacy download en_core_web_sm` (otherwise `SkillExtractor` falls back to `spacy.blank("en")`). |
| `ModuleNotFoundError: No module named 'common'` | Package was not installed in editable mode or command run outside repo root. | Run `pip install --no-build-isolation --no-deps -e .` from the repository root inside `venv`. |
| PowerShell blocks `.\venv\Scripts\Activate.ps1` | Default Windows PowerShell execution policy (`Restricted`). | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or invoke `.\venv\Scripts\python.exe` directly without activation. |

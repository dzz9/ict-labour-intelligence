# ICT Labour Market Intelligence

Automated web-scraping pipeline, NLP/ETL normalization engine, and interactive Streamlit analytics dashboard for Malaysian ICT labour market intelligence.

## Architecture Overview

The repository separates **scraping**, **processing**, and **dashboard & analytics** into independent packages under `src/`, sharing only lightweight configuration, `DATABASE_URL` connection utilities, and the canonical ICT skill taxonomy in `src/common/`.

- See [AGENTS.md](AGENTS.md) for architecture rules, coding conventions, test commands, and banned dependencies.
- See [docs/architecture.md](docs/architecture.md) for subsystem boundaries and data flow.
- See [docs/database.md](docs/database.md) for PostgreSQL schema details and `DATABASE_URL` setup.

## Quickstart

### 1. Configure `DATABASE_URL`

Copy `.env.example` to `.env` (gitignored) and set your PostgreSQL connection URI:

```bash
cp .env.example .env
```

```env
DATABASE_URL=postgresql://user:pass@host:5432/ict_labour_intelligence?sslmode=require
```

In CI/CD or production deployments, set `DATABASE_URL` directly as an OS environment variable (which always takes precedence over `.env`).

### 2. Initialize the Database Schema

```bash
psql "$DATABASE_URL" -f configs/schema.sql
```

### 3. Install Dependencies

Install the full environment or only the extra needed for a specific subsystem:

```bash
# Full workspace dependencies
pip install -r requirements.txt
pip install --no-build-isolation --no-deps -e .

# Or per-subsystem extras via pyproject.toml:
# pip install -e ".[scraper]"
# pip install -e ".[processing]"
# pip install -e ".[dashboard]"
```

### 4. Run Subsystems Independently

```bash
# 1. Collect raw job postings
python scripts/collect_data.py

# 2. Process & normalize raw postings into analytics tables
python scripts/process_raw.py

# 3. Launch the Streamlit analytics dashboard
streamlit run src/dashboard/streamlit_app.py
# or: python scripts/run_dashboard.py
```

### 5. Run Tests

```bash
python -m unittest discover -s tests -v
```

# Database Schema & Credentials

## Credential Management (`DATABASE_URL`)

All database connections across scraping, processing, and analytics use a single `DATABASE_URL` environment variable:

```text
postgresql://user:pass@host:5432/dbname?sslmode=require
```

- **Local development**: Define `DATABASE_URL` in the root `.env` file (gitignored). Copy `.env.example` as a starting template. `src/common/config.py` loads `.env` via `os.environ.setdefault`, so exported shell variables always take precedence.
- **Production / CI**: Inject `DATABASE_URL` directly through your secret manager, container environment, or CI/CD variables with TLS enabled (`?sslmode=require`).
- **Configuration separation**: `configs/settings.ini` holds only non-secret runtime settings (`[scraper]`, `[processing]`, `[dashboard]`). It must never contain database credentials.

## Schema Initialization

Apply the canonical schema dump from `configs/schema.sql`:

```bash
psql "$DATABASE_URL" -f configs/schema.sql
```

## Core Tables

| Table | Role |
|---|---|
| `raw_postings` | Staging table storing scraped JSONB payloads, `(source, source_posting_id)`, URL, timestamp, and `processed` flag. |
| `postings_fact` | Curated fact table of normalized ICT postings (title, seniority, employment type, salary range, dates, active status, dimension FKs). |
| `companies` | Normalized employer dimension table. |
| `locations` | Normalized Malaysian city and state dimension table. |
| `role_categories` | Normalized ICT role category dimension table. |
| `skills` | Canonical ICT skill taxonomy table (`skill_name`, `skill_category`, `taxonomy_code`). |
| `posting_skills` | Bridge table linking `postings_fact` to extracted `skills` with confidence score and extraction method (`regex` / `nlp`). |
| `curriculum_skills` | Academic programme syllabus coverage mappings used by the Academic Planner view. |

from __future__ import annotations

import psycopg


def ensure_companies_schema(conn: psycopg.Connection) -> None:
    """Ensure companies dimension table and postings_fact.company_id column exist."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.companies');")
        has_companies = cur.fetchone()[0] is not None
        if not has_companies:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    company_id SERIAL PRIMARY KEY,
                    company_name VARCHAR(200) NOT NULL UNIQUE
                );
                """
            )

        cur.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'postings_fact'
              AND column_name = 'company_id';
            """
        )
        has_company_id_col = cur.fetchone() is not None
        if not has_company_id_col:
            cur.execute(
                """
                ALTER TABLE postings_fact
                ADD COLUMN IF NOT EXISTS company_id INTEGER REFERENCES companies(company_id);
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_postings_fact_company
                ON postings_fact (company_id);
                """
            )
    conn.commit()

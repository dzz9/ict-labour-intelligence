from __future__ import annotations

import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
)


def fetch_salary_distribution_by_role(
    filters: FilterCriteria | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Compute median, IQR (Q1/Q3), min, and max monthly salary distributions per role category."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH salary_rows AS (
            SELECT
                COALESCE(rc.role_category_name, 'Uncategorized') AS role_category,
                pf.salary_min,
                pf.salary_max,
                (COALESCE(pf.salary_min, pf.salary_max) + COALESCE(pf.salary_max, pf.salary_min)) / 2.0 AS midpoint
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
              AND (pf.salary_min IS NOT NULL OR pf.salary_max IS NOT NULL)
        )
        SELECT
            role_category,
            COUNT(*) AS disclosed_count,
            ROUND(MIN(COALESCE(salary_min, midpoint))::numeric, 0) AS min_salary,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS p25_salary,
            ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS median_salary,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS p75_salary,
            ROUND(MAX(COALESCE(salary_max, midpoint))::numeric, 0) AS max_salary
        FROM salary_rows
        GROUP BY role_category
        ORDER BY median_salary DESC, disclosed_count DESC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    cols = [
        "role_category",
        "disclosed_count",
        "min_salary",
        "p25_salary",
        "median_salary",
        "p75_salary",
        "max_salary",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["disclosed_count"] = df["disclosed_count"].astype(int)
    for col in ("min_salary", "p25_salary", "median_salary", "p75_salary", "max_salary"):
        df[col] = df[col].astype(float)
    return df


def fetch_salary_distribution_by_experience(
    filters: FilterCriteria | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Compute median and interquartile monthly salary distributions by seniority level."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH salary_rows AS (
            SELECT
                COALESCE(pf.seniority_level, 'Unspecified') AS seniority_level,
                pf.salary_min,
                pf.salary_max,
                (COALESCE(pf.salary_min, pf.salary_max) + COALESCE(pf.salary_max, pf.salary_min)) / 2.0 AS midpoint
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
              AND (pf.salary_min IS NOT NULL OR pf.salary_max IS NOT NULL)
        )
        SELECT
            seniority_level,
            COUNT(*) AS disclosed_count,
            ROUND(MIN(COALESCE(salary_min, midpoint))::numeric, 0) AS min_salary,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS p25_salary,
            ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS median_salary,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY midpoint)::numeric, 0) AS p75_salary,
            ROUND(MAX(COALESCE(salary_max, midpoint))::numeric, 0) AS max_salary
        FROM salary_rows
        GROUP BY seniority_level
        ORDER BY median_salary ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    cols = [
        "seniority_level",
        "disclosed_count",
        "min_salary",
        "p25_salary",
        "median_salary",
        "p75_salary",
        "max_salary",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["disclosed_count"] = df["disclosed_count"].astype(int)
    for col in ("min_salary", "p25_salary", "median_salary", "p75_salary", "max_salary"):
        df[col] = df[col].astype(float)
    return df


def fetch_salary_posting_records(
    filters: FilterCriteria | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Fetch individual disclosed salary records for histogram and range distribution plots."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        SELECT
            pf.posting_id,
            pf.job_title,
            COALESCE(rc.role_category_name, 'Uncategorized') AS role_category,
            COALESCE(pf.seniority_level, 'Unspecified') AS seniority_level,
            COALESCE(c.company_name, 'Unknown') AS company_name,
            COALESCE(l.state, 'Unknown') AS state,
            COALESCE(pf.salary_min, pf.salary_max)::float AS salary_min,
            COALESCE(pf.salary_max, pf.salary_min)::float AS salary_max,
            ((COALESCE(pf.salary_min, pf.salary_max) + COALESCE(pf.salary_max, pf.salary_min)) / 2.0)::float AS salary_midpoint
        FROM postings_fact pf
        {joins_sql}
        {where_sql}
          AND (pf.salary_min IS NOT NULL OR pf.salary_max IS NOT NULL)
        ORDER BY salary_midpoint DESC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    cols = [
        "posting_id",
        "job_title",
        "role_category",
        "seniority_level",
        "company_name",
        "state",
        "salary_min",
        "salary_max",
        "salary_midpoint",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows, columns=cols)

from __future__ import annotations

import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
)


def fetch_top_employers(
    filters: FilterCriteria | None = None,
    *,
    limit: int = 15,
    exclude_unknown: bool = True,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Rank employers by posting volume, active postings, distinct role categories, and median salary."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    unknown_clause = "AND COALESCE(c.company_name, 'Unknown') <> 'Unknown'" if exclude_unknown else ""

    query = f"""
        SELECT
            COALESCE(c.company_name, 'Unknown') AS company_name,
            COUNT(pf.posting_id) AS posting_count,
            COUNT(pf.posting_id) FILTER (WHERE pf.is_active IS TRUE) AS active_postings,
            COUNT(DISTINCT pf.role_category_id) AS role_diversity,
            ROUND(
                PERCENTILE_CONT(0.50) WITHIN GROUP (
                    ORDER BY (COALESCE(pf.salary_min, pf.salary_max) + COALESCE(pf.salary_max, pf.salary_min)) / 2.0
                )::numeric,
                0
            ) AS median_salary
        FROM postings_fact pf
        {joins_sql}
        {where_sql}
        {unknown_clause}
        GROUP BY COALESCE(c.company_name, 'Unknown')
        ORDER BY posting_count DESC, company_name ASC
        LIMIT %s;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, [*params, int(limit)])
            rows = cur.fetchall()

    cols = ["company_name", "posting_count", "active_postings", "role_diversity", "median_salary"]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    for col in ("posting_count", "active_postings", "role_diversity"):
        df[col] = df[col].astype(int)
    df["median_salary"] = pd.to_numeric(df["median_salary"], errors="coerce")
    return df


def fetch_employer_hiring_trends(
    filters: FilterCriteria | None = None,
    *,
    top_n_employers: int = 6,
    max_weeks: int = 12,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Calculate weekly hiring volume trends for top employers."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH filtered AS (
            SELECT
                pf.posting_id,
                COALESCE(c.company_name, 'Unknown') AS company_name,
                DATE_TRUNC('week', COALESCE(pf.posted_date, pf.collected_date))::date AS week_start
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
              AND COALESCE(c.company_name, 'Unknown') <> 'Unknown'
        ),
        recent_weeks AS (
            SELECT DISTINCT week_start
            FROM filtered
            WHERE week_start IS NOT NULL
            ORDER BY week_start DESC
            LIMIT %s
        ),
        top_companies AS (
            SELECT f.company_name
            FROM filtered f
            JOIN recent_weeks rw ON rw.week_start = f.week_start
            GROUP BY f.company_name
            ORDER BY COUNT(f.posting_id) DESC, f.company_name ASC
            LIMIT %s
        )
        SELECT
            rw.week_start,
            tc.company_name,
            COUNT(f.posting_id) AS posting_count
        FROM recent_weeks rw
        CROSS JOIN top_companies tc
        LEFT JOIN filtered f
            ON f.week_start = rw.week_start
           AND f.company_name = tc.company_name
        GROUP BY rw.week_start, tc.company_name
        ORDER BY rw.week_start ASC, tc.company_name ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, [*params, int(max_weeks), int(top_n_employers)])
            rows = cur.fetchall()

    cols = ["week_start", "company_name", "posting_count"]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["week_start"] = pd.to_datetime(df["week_start"])
    df["posting_count"] = df["posting_count"].astype(int)
    return df


def fetch_market_weekly_volume(
    filters: FilterCriteria | None = None,
    *,
    max_weeks: int = 12,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Calculate overall weekly posting volume and active employer counts."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH weekly AS (
            SELECT
                DATE_TRUNC('week', COALESCE(pf.posted_date, pf.collected_date))::date AS week_start,
                COUNT(pf.posting_id) AS posting_count,
                COUNT(DISTINCT pf.company_id) FILTER (
                    WHERE COALESCE(c.company_name, 'Unknown') <> 'Unknown'
                ) AS employer_count
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT %s
        )
        SELECT week_start, posting_count, employer_count
        FROM weekly
        ORDER BY week_start ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, [*params, int(max_weeks)])
            rows = cur.fetchall()

    cols = ["week_start", "posting_count", "employer_count"]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["week_start"] = pd.to_datetime(df["week_start"])
    df["posting_count"] = df["posting_count"].astype(int)
    df["employer_count"] = df["employer_count"].astype(int)
    return df

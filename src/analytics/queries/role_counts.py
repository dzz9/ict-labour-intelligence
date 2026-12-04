from __future__ import annotations

import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
)


def fetch_role_category_counts(
    filters: FilterCriteria | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Aggregate posting counts and share percentages per ICT role category."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH role_agg AS (
            SELECT
                COALESCE(rc.role_category_name, 'Uncategorized') AS role_category,
                COUNT(pf.posting_id) AS posting_count
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
            GROUP BY COALESCE(rc.role_category_name, 'Uncategorized')
        ),
        totals AS (
            SELECT SUM(posting_count) AS total_postings FROM role_agg
        )
        SELECT
            ra.role_category,
            ra.posting_count,
            ROUND((ra.posting_count::numeric * 100.0) / NULLIF(t.total_postings, 0), 1) AS share_pct
        FROM role_agg ra
        CROSS JOIN totals t
        ORDER BY ra.posting_count DESC, ra.role_category ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    cols = ["role_category", "posting_count", "share_pct"]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["posting_count"] = df["posting_count"].astype(int)
    df["share_pct"] = df["share_pct"].astype(float)
    return df


def fetch_role_required_skill_percentages(
    role_category: str | None = None,
    filters: FilterCriteria | None = None,
    *,
    limit: int = 20,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Calculate required skill percentages for a target role category (or all filtered roles)."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    role_clause = ""
    role_params: list[object] = []
    if role_category and role_category != "All Roles":
        role_clause = "AND rc.role_category_name = %s"
        role_params.append(role_category)

    query = f"""
        WITH role_postings AS (
            SELECT pf.posting_id
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
            {role_clause}
        ),
        totals AS (
            SELECT COUNT(*) AS role_posting_count FROM role_postings
        )
        SELECT
            s.skill_id,
            s.skill_name,
            COALESCE(s.skill_category, 'Other') AS skill_category,
            COUNT(DISTINCT ps.posting_id) AS mention_count,
            t.role_posting_count,
            ROUND(
                (COUNT(DISTINCT ps.posting_id)::numeric * 100.0)
                / NULLIF(t.role_posting_count, 0),
                1
            ) AS required_pct
        FROM role_postings rp
        JOIN posting_skills ps ON ps.posting_id = rp.posting_id
        JOIN skills s ON s.skill_id = ps.skill_id
        CROSS JOIN totals t
        GROUP BY s.skill_id, s.skill_name, s.skill_category, t.role_posting_count
        ORDER BY mention_count DESC, s.skill_name ASC
        LIMIT %s;
    """
    all_params = [*params, *role_params, int(limit)]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, all_params)
            rows = cur.fetchall()

    cols = [
        "skill_id",
        "skill_name",
        "skill_category",
        "mention_count",
        "role_posting_count",
        "required_pct",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["skill_id"] = df["skill_id"].astype(int)
    df["mention_count"] = df["mention_count"].astype(int)
    df["role_posting_count"] = df["role_posting_count"].astype(int)
    df["required_pct"] = df["required_pct"].astype(float)
    return df

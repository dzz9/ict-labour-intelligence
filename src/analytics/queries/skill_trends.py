from __future__ import annotations

import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
)


def fetch_skill_ranking(
    filters: FilterCriteria | None = None,
    *,
    limit: int = 25,
    skill_category: str | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Rank skills by posting mention count and share percentage of filtered postings."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    cat_clause = ""
    cat_params: list[object] = []
    if skill_category and skill_category != "All":
        cat_clause = "AND COALESCE(s.skill_category, 'Other') = %s"
        cat_params.append(skill_category)

    query = f"""
        WITH filtered_postings AS (
            SELECT pf.posting_id
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
        ),
        totals AS (
            SELECT COUNT(*) AS total_postings FROM filtered_postings
        )
        SELECT
            s.skill_id,
            s.skill_name,
            COALESCE(s.skill_category, 'Other') AS skill_category,
            COUNT(DISTINCT ps.posting_id) AS mention_count,
            t.total_postings,
            ROUND(
                (COUNT(DISTINCT ps.posting_id)::numeric * 100.0)
                / NULLIF(t.total_postings, 0),
                1
            ) AS share_pct,
            ROUND(AVG(COALESCE(ps.confidence_score, 1.0))::numeric, 2) AS avg_confidence
        FROM filtered_postings fp
        JOIN posting_skills ps ON ps.posting_id = fp.posting_id
        JOIN skills s ON s.skill_id = ps.skill_id
        CROSS JOIN totals t
        WHERE 1=1 {cat_clause}
        GROUP BY s.skill_id, s.skill_name, s.skill_category, t.total_postings
        ORDER BY mention_count DESC, s.skill_name ASC
        LIMIT %s;
    """
    all_params = [*params, *cat_params, int(limit)]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, all_params)
            rows = cur.fetchall()

    cols = [
        "skill_id",
        "skill_name",
        "skill_category",
        "mention_count",
        "total_postings",
        "share_pct",
        "avg_confidence",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["mention_count"] = df["mention_count"].astype(int)
    df["total_postings"] = df["total_postings"].astype(int)
    df["share_pct"] = df["share_pct"].astype(float)
    df["avg_confidence"] = df["avg_confidence"].astype(float)
    return df


def fetch_weekly_skill_frequencies(
    filters: FilterCriteria | None = None,
    *,
    top_n: int = 6,
    selected_skills: list[str] | None = None,
    max_weeks: int = 12,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Calculate weekly skill mention frequencies and weekly share percentages."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    if selected_skills:
        skill_selector_cte = """
            target_skills AS (
                SELECT skill_id, skill_name
                FROM skills
                WHERE skill_name = ANY(%s)
            )
        """
        selector_params: list[object] = [list(selected_skills)]
    else:
        skill_selector_cte = """
            target_skills AS (
                SELECT s.skill_id, s.skill_name
                FROM filtered_postings fp
                JOIN posting_skills ps ON ps.posting_id = fp.posting_id
                JOIN skills s ON s.skill_id = ps.skill_id
                GROUP BY s.skill_id, s.skill_name
                ORDER BY COUNT(DISTINCT ps.posting_id) DESC, s.skill_name ASC
                LIMIT %s
            )
        """
        selector_params = [int(top_n)]

    query = f"""
        WITH filtered_postings AS (
            SELECT
                pf.posting_id,
                DATE_TRUNC('week', COALESCE(pf.posted_date, pf.collected_date))::date AS week_start
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
        ),
        recent_weeks AS (
            SELECT DISTINCT week_start
            FROM filtered_postings
            WHERE week_start IS NOT NULL
            ORDER BY week_start DESC
            LIMIT %s
        ),
        weekly_totals AS (
            SELECT fp.week_start, COUNT(*) AS weekly_postings
            FROM filtered_postings fp
            JOIN recent_weeks rw ON rw.week_start = fp.week_start
            GROUP BY fp.week_start
        ),
        {skill_selector_cte}
        SELECT
            wt.week_start,
            ts.skill_name,
            COUNT(DISTINCT ps.posting_id) AS mention_count,
            wt.weekly_postings,
            ROUND(
                (COUNT(DISTINCT ps.posting_id)::numeric * 100.0)
                / NULLIF(wt.weekly_postings, 0),
                1
            ) AS weekly_share_pct
        FROM weekly_totals wt
        CROSS JOIN target_skills ts
        LEFT JOIN filtered_postings fp
            ON fp.week_start = wt.week_start
        LEFT JOIN posting_skills ps
            ON ps.posting_id = fp.posting_id
           AND ps.skill_id = ts.skill_id
        GROUP BY wt.week_start, wt.weekly_postings, ts.skill_name
        ORDER BY wt.week_start ASC, ts.skill_name ASC;
    """
    all_params = [*params, int(max_weeks), *selector_params]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, all_params)
            rows = cur.fetchall()

    cols = ["week_start", "skill_name", "mention_count", "weekly_postings", "weekly_share_pct"]
    if not rows:
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=cols)
    df["week_start"] = pd.to_datetime(df["week_start"])
    df["mention_count"] = df["mention_count"].astype(int)
    df["weekly_postings"] = df["weekly_postings"].astype(int)
    df["weekly_share_pct"] = df["weekly_share_pct"].astype(float)
    return df


def fetch_surging_decaying_skills(
    filters: FilterCriteria | None = None,
    *,
    recent_days: int = 14,
    min_total_mentions: int = 2,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Identify skills surging in demand vs decaying by comparing recent vs prior share of postings."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH filtered_postings AS (
            SELECT
                pf.posting_id,
                COALESCE(pf.posted_date, pf.collected_date) AS eff_date
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
        ),
        date_anchor AS (
            SELECT
                MAX(eff_date) AS max_date,
                (MAX(eff_date) - (%s * INTERVAL '1 day'))::date AS cutoff_date
            FROM filtered_postings
        ),
        windowed_postings AS (
            SELECT
                fp.posting_id,
                CASE
                    WHEN fp.eff_date > da.cutoff_date THEN 'recent'
                    ELSE 'prior'
                END AS period
            FROM filtered_postings fp
            CROSS JOIN date_anchor da
        ),
        period_totals AS (
            SELECT
                COUNT(*) FILTER (WHERE period = 'recent') AS recent_postings,
                COUNT(*) FILTER (WHERE period = 'prior') AS prior_postings
            FROM windowed_postings
        ),
        skill_windows AS (
            SELECT
                s.skill_id,
                s.skill_name,
                COALESCE(s.skill_category, 'Other') AS skill_category,
                COUNT(DISTINCT wp.posting_id) FILTER (WHERE wp.period = 'recent') AS recent_mentions,
                COUNT(DISTINCT wp.posting_id) FILTER (WHERE wp.period = 'prior') AS prior_mentions,
                COUNT(DISTINCT wp.posting_id) AS total_mentions
            FROM windowed_postings wp
            JOIN posting_skills ps ON ps.posting_id = wp.posting_id
            JOIN skills s ON s.skill_id = ps.skill_id
            GROUP BY s.skill_id, s.skill_name, s.skill_category
            HAVING COUNT(DISTINCT wp.posting_id) >= %s
        )
        SELECT
            sw.skill_name,
            sw.skill_category,
            sw.recent_mentions,
            sw.prior_mentions,
            sw.total_mentions,
            pt.recent_postings,
            pt.prior_postings,
            COALESCE(
                ROUND((sw.recent_mentions::numeric * 100.0) / NULLIF(pt.recent_postings, 0), 1),
                0.0
            ) AS recent_share_pct,
            COALESCE(
                ROUND((sw.prior_mentions::numeric * 100.0) / NULLIF(pt.prior_postings, 0), 1),
                0.0
            ) AS prior_share_pct
        FROM skill_windows sw
        CROSS JOIN period_totals pt
        ORDER BY sw.total_mentions DESC, sw.skill_name ASC;
    """
    all_params = [*params, int(recent_days), int(min_total_mentions)]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, all_params)
            rows = cur.fetchall()

    cols = [
        "skill_name",
        "skill_category",
        "recent_mentions",
        "prior_mentions",
        "total_mentions",
        "recent_postings",
        "prior_postings",
        "recent_share_pct",
        "prior_share_pct",
    ]
    if not rows:
        return pd.DataFrame(
            columns=[*cols, "momentum_pp", "trend_direction"]
        )

    df = pd.DataFrame(rows, columns=cols)
    for int_col in ("recent_mentions", "prior_mentions", "total_mentions", "recent_postings", "prior_postings"):
        df[int_col] = df[int_col].astype(int)
    df["recent_share_pct"] = df["recent_share_pct"].astype(float)
    df["prior_share_pct"] = df["prior_share_pct"].astype(float)

    # Guard if prior window has 0 postings (e.g., narrow single-week filter)
    if (df["prior_postings"] == 0).all():
        df["momentum_pp"] = 0.0
    else:
        df["momentum_pp"] = (df["recent_share_pct"] - df["prior_share_pct"]).round(1)

    def _classify(delta: float) -> str:
        if delta >= 1.5:
            return "Surging"
        if delta <= -1.5:
            return "Decaying"
        return "Stable"

    df["trend_direction"] = df["momentum_pp"].map(_classify)
    return df.sort_values(by=["momentum_pp", "total_mentions"], ascending=[False, False]).reset_index(drop=True)

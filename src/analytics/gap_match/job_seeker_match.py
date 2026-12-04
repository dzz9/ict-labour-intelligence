from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
    load_config,
)
from analytics.queries.role_counts import fetch_role_required_skill_percentages

WELL_MATCHED_THRESHOLD_PCT = load_config().getfloat(
    "dashboard", "well_matched_threshold_pct", fallback=80.0
)


@dataclass
class RoleSkillGapResult:
    """Outcome of personal skill-match & gap analysis against a target role's top skills."""

    role_category: str
    role_has_data: bool
    match_percentage: float
    is_well_matched: bool
    status_message: str
    matched_skills: list[str] = field(default_factory=list)
    missing_skills_ranked: pd.DataFrame = field(default_factory=pd.DataFrame)
    top_role_skills_count: int = 0


def compute_skill_match_condition(
    personal_skills: set[str] | list[str],
    role_skills_df: pd.DataFrame,
    *,
    role_label: str = "Selected Role",
    well_matched_threshold: float = WELL_MATCHED_THRESHOLD_PCT,
) -> RoleSkillGapResult:
    """Pure computation of skill-match percentage and >=80% well-matched vs ranked missing skills."""
    missing_cols = [
        "priority_rank",
        "skill_name",
        "skill_category",
        "mention_count",
        "required_pct",
        "projected_match_pct",
    ]
    if role_skills_df.empty:
        return RoleSkillGapResult(
            role_category=role_label,
            role_has_data=False,
            match_percentage=0.0,
            is_well_matched=False,
            status_message=f"No skill demand records match the current filters for {role_label}.",
            missing_skills_ranked=pd.DataFrame(columns=missing_cols),
            top_role_skills_count=0,
        )

    personal_lower = {s.strip().lower() for s in personal_skills if s and s.strip()}

    ordered_df = role_skills_df.sort_values(
        by=["mention_count", "required_pct", "skill_name"],
        ascending=[False, False, True],
    ).reset_index(drop=True)

    total_top = len(ordered_df)
    matched_mask = ordered_df["skill_name"].str.lower().isin(personal_lower)
    matched_skills = ordered_df.loc[matched_mask, "skill_name"].tolist()
    matched_count = len(matched_skills)

    match_pct = round((matched_count * 100.0) / total_top, 1)
    is_well_matched = match_pct >= well_matched_threshold

    missing_df = ordered_df.loc[~matched_mask].copy().reset_index(drop=True)
    if not missing_df.empty:
        missing_df.insert(0, "priority_rank", range(1, len(missing_df) + 1))
        missing_df["projected_match_pct"] = [
            round(((matched_count + idx) * 100.0) / total_top, 1)
            for idx in range(1, len(missing_df) + 1)
        ]
        missing_df = missing_df[missing_cols]
    else:
        missing_df = pd.DataFrame(columns=missing_cols)

    if is_well_matched:
        status_msg = (
            f"Well Matched! Your personal skills cover {match_pct:.1f}% "
            f"({matched_count}/{total_top}) of the top skills demanded for {role_label}."
        )
    else:
        status_msg = (
            f"Skill Match: {match_pct:.1f}% ({matched_count}/{total_top} top skills) for {role_label} "
            f"(target >= {well_matched_threshold:.0f}%). Focus on the frequency-ranked skills below next."
        )

    return RoleSkillGapResult(
        role_category=role_label,
        role_has_data=True,
        match_percentage=match_pct,
        is_well_matched=is_well_matched,
        status_message=status_msg,
        matched_skills=matched_skills,
        missing_skills_ranked=missing_df,
        top_role_skills_count=total_top,
    )


def evaluate_role_skill_gap(
    personal_skills: set[str] | list[str],
    role_category: str,
    filters: FilterCriteria | None = None,
    *,
    top_n_skills: int = 10,
    well_matched_threshold: float = WELL_MATCHED_THRESHOLD_PCT,
    dsn: str | None = DB_DSN,
) -> RoleSkillGapResult:
    """Fetch top skills for a selected role and evaluate personal skill-match & missing skills."""
    role_skills_df = fetch_role_required_skill_percentages(
        role_category=role_category,
        filters=filters,
        limit=top_n_skills,
        dsn=dsn,
    )
    return compute_skill_match_condition(
        personal_skills=personal_skills,
        role_skills_df=role_skills_df,
        role_label=role_category,
        well_matched_threshold=well_matched_threshold,
    )


def compute_multi_role_match_meters(
    personal_skills: set[str] | list[str],
    filters: FilterCriteria | None = None,
    *,
    top_n_skills: int = 10,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Compute user skill match % across every active ICT role category."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        WITH filtered AS (
            SELECT
                pf.posting_id,
                COALESCE(rc.role_category_name, 'Uncategorized') AS role_category
            FROM postings_fact pf
            {joins_sql}
            {where_sql}
              AND rc.role_category_name IS NOT NULL
        ),
        role_totals AS (
            SELECT role_category, COUNT(*) AS posting_count
            FROM filtered
            GROUP BY role_category
        ),
        ranked_role_skills AS (
            SELECT
                f.role_category,
                s.skill_name,
                COUNT(DISTINCT ps.posting_id) AS mention_count,
                ROW_NUMBER() OVER (
                    PARTITION BY f.role_category
                    ORDER BY COUNT(DISTINCT ps.posting_id) DESC, s.skill_name ASC
                ) AS rn
            FROM filtered f
            JOIN posting_skills ps ON ps.posting_id = f.posting_id
            JOIN skills s ON s.skill_id = ps.skill_id
            GROUP BY f.role_category, s.skill_name
        )
        SELECT
            rrs.role_category,
            rt.posting_count,
            rrs.skill_name,
            rrs.mention_count
        FROM ranked_role_skills rrs
        JOIN role_totals rt ON rt.role_category = rrs.role_category
        WHERE rrs.rn <= %s
        ORDER BY rt.posting_count DESC, rrs.role_category ASC, rrs.rn ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, [*params, int(top_n_skills)])
            rows = cur.fetchall()

    cols = [
        "role_category",
        "posting_count",
        "top_skills_evaluated",
        "matched_skills_count",
        "match_pct",
        "is_well_matched",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)

    personal_lower = {s.strip().lower() for s in personal_skills if s and s.strip()}
    grouped: dict[str, dict[str, Any]] = {}
    for role_cat, post_cnt, skill_name, _ in rows:
        entry = grouped.setdefault(
            role_cat,
            {"posting_count": int(post_cnt), "skills": []},
        )
        entry["skills"].append(skill_name)

    records: list[dict[str, Any]] = []
    for role_cat, info in grouped.items():
        skills_list = info["skills"]
        total_eval = len(skills_list)
        matched_cnt = sum(1 for sk in skills_list if sk.lower() in personal_lower)
        pct = round((matched_cnt * 100.0) / total_eval, 1) if total_eval else 0.0
        records.append(
            {
                "role_category": role_cat,
                "posting_count": info["posting_count"],
                "top_skills_evaluated": total_eval,
                "matched_skills_count": matched_cnt,
                "match_pct": pct,
                "is_well_matched": pct >= WELL_MATCHED_THRESHOLD_PCT,
            }
        )

    df = pd.DataFrame(records, columns=cols)
    return df.sort_values(by=["match_pct", "posting_count"], ascending=[False, False]).reset_index(drop=True)


def compare_two_roles_skills(
    role_a: str,
    role_b: str,
    personal_skills: set[str] | list[str] | None = None,
    filters: FilterCriteria | None = None,
    *,
    limit: int = 15,
    dsn: str | None = DB_DSN,
) -> dict[str, Any]:
    """Compare required skill percentages and overlap between two role categories."""
    df_a = fetch_role_required_skill_percentages(role_a, filters=filters, limit=limit, dsn=dsn)
    df_b = fetch_role_required_skill_percentages(role_b, filters=filters, limit=limit, dsn=dsn)

    skills_a = set(df_a["skill_name"].tolist()) if not df_a.empty else set()
    skills_b = set(df_b["skill_name"].tolist()) if not df_b.empty else set()

    shared_skills = sorted(skills_a & skills_b)
    distinct_a = sorted(skills_a - skills_b)
    distinct_b = sorted(skills_b - skills_a)

    merged = pd.merge(
        df_a[["skill_name", "skill_category", "required_pct", "mention_count"]].rename(
            columns={"required_pct": "role_a_pct", "mention_count": "role_a_mentions"}
        ),
        df_b[["skill_name", "skill_category", "required_pct", "mention_count"]].rename(
            columns={"required_pct": "role_b_pct", "mention_count": "role_b_mentions"}
        ),
        on=["skill_name", "skill_category"],
        how="outer",
    )
    if not merged.empty:
        merged["role_a_pct"] = merged["role_a_pct"].fillna(0.0).astype(float)
        merged["role_b_pct"] = merged["role_b_pct"].fillna(0.0).astype(float)
        merged["role_a_mentions"] = merged["role_a_mentions"].fillna(0).astype(int)
        merged["role_b_mentions"] = merged["role_b_mentions"].fillna(0).astype(int)
        merged["pct_diff"] = (merged["role_a_pct"] - merged["role_b_pct"]).round(1)
        merged["max_pct"] = merged[["role_a_pct", "role_b_pct"]].max(axis=1)
        personal_lower = {s.strip().lower() for s in (personal_skills or []) if s and s.strip()}
        merged["user_has_skill"] = merged["skill_name"].str.lower().isin(personal_lower)
        merged = merged.sort_values(by=["max_pct", "skill_name"], ascending=[False, True]).reset_index(
            drop=True
        )

    gap_a = compute_skill_match_condition(personal_skills or [], df_a.head(10), role_label=role_a)
    gap_b = compute_skill_match_condition(personal_skills or [], df_b.head(10), role_label=role_b)

    return {
        "role_a": role_a,
        "role_b": role_b,
        "shared_skills": shared_skills,
        "distinct_role_a": distinct_a,
        "distinct_role_b": distinct_b,
        "comparison_df": merged,
        "role_a_match": gap_a,
        "role_b_match": gap_b,
    }

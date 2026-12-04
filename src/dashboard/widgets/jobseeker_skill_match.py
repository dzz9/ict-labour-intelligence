from __future__ import annotations

from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.gap_match.job_seeker_match import (
    WELL_MATCHED_THRESHOLD_PCT,
    compute_multi_role_match_meters,
    evaluate_role_skill_gap,
)

WIDGET_META = {
    "id": "jobseeker_skill_match",
    "title": "User Skill Match Meters & Personal Skill-Gap Analysis",
    "subtitle": "Evaluate personal skill-match ratios across ICT roles and identify next skills to learn.",
    "default_span": "full",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render multi-role skill match meters and conditional >=80% skill-gap analysis."""
    personal_skills: list[str] = st.session_state.get("personal_skills", [])
    roles: list[str] = list(meta.get("role_categories", []))

    if not roles:
        st.info("No role categories available in database.")
        return

    if "js_target_role" not in st.session_state or st.session_state["js_target_role"] not in roles:
        st.session_state["js_target_role"] = roles[0]

    meters_df = compute_multi_role_match_meters(
        personal_skills=personal_skills,
        filters=filters,
        top_n_skills=10,
        dsn=dsn,
    )

    st.markdown("##### Role Readiness Match Meters (Top 10 Skills per Role)")
    if not personal_skills:
        st.caption(
            "Tip: Select your skills in the **Personal Skills Checklist** in the left sidebar "
            "(or click **Sample Profile**) to populate your match meters."
        )

    if not meters_df.empty:
        meters_df["threshold_band"] = meters_df["is_well_matched"].map(
            lambda ok: "Well Matched (>=80%)" if ok else "Developing (<80%)"
        )
        threshold_rule = (
            alt.Chart(pd.DataFrame({"x": [WELL_MATCHED_THRESHOLD_PCT]}))
            .mark_rule(color="#16a34a", strokeDash=[5, 4], strokeWidth=2)
            .encode(x="x:Q")
        )
        meter_bars = (
            alt.Chart(meters_df)
            .mark_bar(cornerRadiusEnd=5)
            .encode(
                x=alt.X(
                    "match_pct:Q",
                    title="Personal Skill Match (%)",
                    scale=alt.Scale(domain=[0, 100]),
                ),
                y=alt.Y("role_category:N", sort="-x", title=None, axis=alt.Axis(labelLimit=210)),
                color=alt.Color(
                    "threshold_band:N",
                    title="Match Status",
                    scale=alt.Scale(
                        domain=["Well Matched (>=80%)", "Developing (<80%)"],
                        range=["#16a34a", "#f59e0b"],
                    ),
                    legend=alt.Legend(orient="top"),
                ),
                tooltip=[
                    alt.Tooltip("role_category:N", title="Role Category"),
                    alt.Tooltip("match_pct:Q", title="Match (%)", format=".1f"),
                    alt.Tooltip("matched_skills_count:Q", title="Matched Top Skills"),
                    alt.Tooltip("top_skills_evaluated:Q", title="Evaluated Top Skills"),
                    alt.Tooltip("posting_count:Q", title="Market Postings"),
                ],
            )
            .properties(height=max(220, len(meters_df) * 26))
        )
        st.altair_chart(meter_bars + threshold_rule, width="stretch")

    st.divider()
    ctl1, ctl2, ctl3 = st.columns([2, 1, 2])
    with ctl1:
        target_role = st.selectbox(
            "Target Role for Skill-Gap Analysis",
            options=roles,
            key="js_target_role",
        )
    with ctl2:
        top_n_eval = st.selectbox(
            "Top Skills Benchmark",
            options=[5, 8, 10, 12, 15],
            index=2,
            key="js_gap_top_n",
        )
    with ctl3:
        st.write("")
        gap_toggle = st.toggle(
            "Enable Skill-Gap Analysis",
            key="js_skill_gap_toggle",
            help="Computes personal skill-match % against the selected role's top skills (>=80% well matched vs ranked missing skills).",
        )

    if not gap_toggle:
        st.info(
            "Enable **Skill-Gap Analysis** above to evaluate your personal skills checklist "
            f"against **{target_role}**'s top demanded skills."
        )
        return

    gap_res = evaluate_role_skill_gap(
        personal_skills=personal_skills,
        role_category=target_role,
        filters=filters,
        top_n_skills=int(top_n_eval),
        well_matched_threshold=WELL_MATCHED_THRESHOLD_PCT,
        dsn=dsn,
    )

    if not gap_res.role_has_data:
        st.warning(gap_res.status_message)
        return

    st.progress(
        min(max(gap_res.match_percentage / 100.0, 0.0), 1.0),
        text=(
            f"{target_role} Skill Match: {gap_res.match_percentage:.1f}% "
            f"({len(gap_res.matched_skills)}/{gap_res.top_role_skills_count} top skills)"
        ),
    )

    if gap_res.is_well_matched:
        st.success(f"**Well Matched (>=80%)** — {gap_res.status_message}")
        if gap_res.matched_skills:
            st.markdown(
                "**Matched Core Skills:** "
                + " · ".join(f"`{sk}`" for sk in gap_res.matched_skills)
            )
        if not gap_res.missing_skills_ranked.empty:
            st.caption(
                "Optional stretch skills to reach 100%: "
                + ", ".join(gap_res.missing_skills_ranked["skill_name"].tolist())
            )
    else:
        st.warning(gap_res.status_message)
        if gap_res.matched_skills:
            st.caption("Already matched: " + ", ".join(gap_res.matched_skills))

        st.markdown(f"##### Missing Skills to Learn Next for {target_role} (Ranked by Posting Frequency)")
        st.dataframe(
            gap_res.missing_skills_ranked,
            hide_index=True,
            width="stretch",
            column_config={
                "priority_rank": st.column_config.NumberColumn("Learn Order", format="#%d"),
                "skill_name": st.column_config.TextColumn("Missing Skill"),
                "skill_category": st.column_config.TextColumn("Category"),
                "mention_count": st.column_config.NumberColumn("Role Postings Requiring"),
                "required_pct": st.column_config.ProgressColumn(
                    "Role Demand (%)",
                    min_value=0.0,
                    max_value=100.0,
                    format="%.1f%%",
                ),
                "projected_match_pct": st.column_config.ProgressColumn(
                    "Cumulative Match After Learning",
                    min_value=0.0,
                    max_value=100.0,
                    format="%.1f%%",
                ),
            },
        )

from __future__ import annotations

from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.gap_match.job_seeker_match import compare_two_roles_skills

WIDGET_META = {
    "id": "jobseeker_role_compare",
    "title": "Role-to-Role Skill Comparison Tool",
    "subtitle": "Compare required skill percentages, transferable skills, and personal readiness between two roles.",
    "default_span": "full",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render side-by-side comparison of required skills between two ICT role categories."""
    roles: list[str] = list(meta.get("role_categories", []))
    if len(roles) < 2:
        st.info("At least two role categories are required to run role comparisons.")
        return

    c1, c2 = st.columns(2)
    with c1:
        role_a = st.selectbox("Primary Role (Role A)", options=roles, index=0, key="js_cmp_role_a")
    with c2:
        default_b_idx = 1 if roles[1] != role_a else 0
        role_b = st.selectbox("Comparison Role (Role B)", options=roles, index=default_b_idx, key="js_cmp_role_b")

    personal_skills: list[str] = st.session_state.get("personal_skills", [])
    cmp_data = compare_two_roles_skills(
        role_a=role_a,
        role_b=role_b,
        personal_skills=personal_skills,
        filters=filters,
        limit=15,
        dsn=dsn,
    )

    comp_df: pd.DataFrame = cmp_data["comparison_df"]
    if comp_df.empty:
        st.info("No skill demand data found for the selected roles under current filters.")
        return

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric(f"My Match: {role_a}", f"{cmp_data['role_a_match'].match_percentage:.1f}%")
    with m2:
        st.metric(f"My Match: {role_b}", f"{cmp_data['role_b_match'].match_percentage:.1f}%")
    with m3:
        st.metric("Shared Core Skills", f"{len(cmp_data['shared_skills'])}")
    with m4:
        st.metric(
            "Role-Specific Skills",
            f"{len(cmp_data['distinct_role_a']) + len(cmp_data['distinct_role_b'])}",
        )

    long_df = comp_df.head(14).melt(
        id_vars=["skill_name", "skill_category", "max_pct"],
        value_vars=["role_a_pct", "role_b_pct"],
        var_name="role_key",
        value_name="required_pct",
    )
    long_df["role_label"] = long_df["role_key"].map(
        {"role_a_pct": f"A: {role_a}", "role_b_pct": f"B: {role_b}"}
    )

    grouped_chart = (
        alt.Chart(long_df)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X("required_pct:Q", title="Required in Postings (%)", scale=alt.Scale(domain=[0, 100])),
            y=alt.Y(
                "skill_name:N",
                sort=alt.EncodingSortField(field="max_pct", order="descending"),
                title=None,
                axis=alt.Axis(labelLimit=190),
            ),
            yOffset="role_label:N",
            color=alt.Color(
                "role_label:N",
                title="Compared Roles",
                scale=alt.Scale(range=["#2563eb", "#9333ea"]),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=[
                alt.Tooltip("skill_name:N", title="Skill"),
                alt.Tooltip("role_label:N", title="Role"),
                alt.Tooltip("required_pct:Q", title="Required (%)", format=".1f"),
            ],
        )
        .properties(height=max(320, len(comp_df.head(14)) * 34))
    )
    st.altair_chart(grouped_chart, width="stretch")

    col_shared, col_da, col_db = st.columns(3)
    with col_shared:
        st.markdown("**Shared Transferable Skills**")
        st.caption(", ".join(cmp_data["shared_skills"]) if cmp_data["shared_skills"] else "None")
    with col_da:
        st.markdown(f"**Distinct to {role_a}**")
        st.caption(", ".join(cmp_data["distinct_role_a"]) if cmp_data["distinct_role_a"] else "None")
    with col_db:
        st.markdown(f"**Distinct to {role_b}**")
        st.caption(", ".join(cmp_data["distinct_role_b"]) if cmp_data["distinct_role_b"] else "None")

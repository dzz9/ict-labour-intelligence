from __future__ import annotations

from typing import Any

import altair as alt
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.role_counts import fetch_role_required_skill_percentages

WIDGET_META = {
    "id": "jobseeker_required_skills",
    "title": "Required Skill Percentages by Role",
    "subtitle": "Share of job postings requiring each skill, highlighting skills already in your personal checklist.",
    "default_span": "half",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render horizontal percentage chart of required skills for a chosen ICT role."""
    roles = ["All Roles"] + list(meta.get("role_categories", []))
    default_role = st.session_state.get("js_target_role", roles[1] if len(roles) > 1 else "All Roles")
    if default_role not in roles:
        default_role = roles[0]

    c1, c2 = st.columns([2, 1])
    with c1:
        chosen_role = st.selectbox(
            "Role Scope",
            options=roles,
            index=roles.index(default_role),
            key="js_req_skills_role_sel",
        )
    with c2:
        limit_n = st.slider("Top Skills", min_value=6, max_value=25, value=12, key="js_req_skills_limit")

    req_df = fetch_role_required_skill_percentages(
        role_category=chosen_role,
        filters=filters,
        limit=limit_n,
        dsn=dsn,
    )
    if req_df.empty:
        st.info("No skill requirements found for the selected role and filter combination.")
        return

    personal_lower = {s.lower() for s in st.session_state.get("personal_skills", [])}
    req_df["checklist_status"] = req_df["skill_name"].map(
        lambda s: "In Personal Checklist" if s.lower() in personal_lower else "Not Yet Checked"
    )

    chart = (
        alt.Chart(req_df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                "required_pct:Q",
                title="% of Postings Requiring Skill",
                scale=alt.Scale(domain=[0, 100]),
            ),
            y=alt.Y("skill_name:N", sort="-x", title=None, axis=alt.Axis(labelLimit=180)),
            color=alt.Color(
                "checklist_status:N",
                title="My Readiness",
                scale=alt.Scale(
                    domain=["In Personal Checklist", "Not Yet Checked"],
                    range=["#16a34a", "#3b82f6"],
                ),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=[
                alt.Tooltip("skill_name:N", title="Skill"),
                alt.Tooltip("skill_category:N", title="Category"),
                alt.Tooltip("required_pct:Q", title="Required in (%)", format=".1f"),
                alt.Tooltip("mention_count:Q", title="Matching Postings"),
                alt.Tooltip("role_posting_count:Q", title="Total Role Postings"),
                alt.Tooltip("checklist_status:N", title="Personal Status"),
            ],
        )
        .properties(height=max(300, len(req_df) * 25))
    )
    st.altair_chart(chart, width="stretch")

from __future__ import annotations

from typing import Any

import altair as alt
import streamlit as st

from analytics.curriculum_syllabus import get_covered_skill_names, has_available_syllabus
from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.skill_trends import fetch_skill_ranking

WIDGET_META = {
    "id": "academic_skill_ranking",
    "title": "Market Skill Demand Ranking",
    "subtitle": "Top skills ranked by employer job posting mentions and market demand share.",
    "default_span": "half",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render ranked bar chart of demanded ICT skills, optionally overlaid with syllabus coverage."""
    categories = ["All"] + sorted({s["skill_category"] for s in meta.get("skills", [])})
    c1, c2 = st.columns([2, 1])
    with c1:
        selected_cat = st.selectbox(
            "Skill Category",
            options=categories,
            key="acad_rank_cat_filter",
        )
    with c2:
        top_n = st.slider("Top N", min_value=8, max_value=30, value=15, step=1, key="acad_rank_top_n")

    rank_df = fetch_skill_ranking(
        filters,
        limit=top_n,
        skill_category=selected_cat,
        dsn=dsn,
    )
    if rank_df.empty:
        st.info("No skill demand records match the selected category and sidebar filters.")
        return

    compare_enabled = bool(st.session_state.get("acad_syllabus_compare_toggle", False))
    selected_prog = (
        st.session_state["acad_pending_selected_programme"]
        if "acad_pending_selected_programme" in st.session_state
        else st.session_state.get("acad_selected_programme")
    )
    overlay_syllabus = compare_enabled and bool(selected_prog) and has_available_syllabus(selected_prog, dsn=dsn)

    if overlay_syllabus:
        covered_set = get_covered_skill_names(str(selected_prog), dsn=dsn)
        rank_df["coverage_status"] = rank_df["skill_name"].map(
            lambda s: "Covered in Syllabus" if s in covered_set else "Curriculum Gap"
        )
        color_enc = alt.Color(
            "coverage_status:N",
            title="Syllabus Alignment",
            scale=alt.Scale(
                domain=["Covered in Syllabus", "Curriculum Gap"],
                range=["#16a34a", "#ea580c"],
            ),
            legend=alt.Legend(orient="top"),
        )
    else:
        color_enc = alt.Color(
            "skill_category:N",
            title="Category",
            legend=alt.Legend(orient="bottom", columns=2),
        )

    chart = (
        alt.Chart(rank_df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("mention_count:Q", title="Job Posting Mentions"),
            y=alt.Y("skill_name:N", sort="-x", title=None, axis=alt.Axis(labelLimit=180)),
            color=color_enc,
            tooltip=[
                alt.Tooltip("skill_name:N", title="Skill"),
                alt.Tooltip("skill_category:N", title="Category"),
                alt.Tooltip("mention_count:Q", title="Mentions"),
                alt.Tooltip("share_pct:Q", title="Share of Postings (%)", format=".1f"),
            ],
        )
        .properties(height=max(320, len(rank_df) * 24))
    )
    st.altair_chart(chart, width="stretch")

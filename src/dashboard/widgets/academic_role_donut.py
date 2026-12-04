from __future__ import annotations

from typing import Any

import altair as alt
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.role_counts import fetch_role_category_counts

WIDGET_META = {
    "id": "academic_role_donut",
    "title": "ICT Role Category Demand Share",
    "subtitle": "Proportional breakdown of job postings across normalized ICT role categories.",
    "default_span": "half",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render donut chart and compact share breakdown of ICT role categories."""
    role_df = fetch_role_category_counts(filters, dsn=dsn)
    if role_df.empty:
        st.info("No postings match the active filters to display role category distribution.")
        return

    donut = (
        alt.Chart(role_df)
        .mark_arc(innerRadius=68, outerRadius=125, padAngle=0.015, cornerRadius=4)
        .encode(
            theta=alt.Theta("posting_count:Q", stack=True),
            color=alt.Color(
                "role_category:N",
                title="Role Category",
                sort=alt.EncodingSortField(field="posting_count", order="descending"),
                legend=alt.Legend(orient="right", labelLimit=190),
            ),
            tooltip=[
                alt.Tooltip("role_category:N", title="Role Category"),
                alt.Tooltip("posting_count:Q", title="Postings"),
                alt.Tooltip("share_pct:Q", title="Market Share (%)", format=".1f"),
            ],
        )
        .properties(height=300)
    )
    st.altair_chart(donut, width="stretch")

    top_row = role_df.iloc[0]
    st.caption(
        f"Leading category: **{top_row['role_category']}** "
        f"({top_row['posting_count']:,} postings, {top_row['share_pct']:.1f}% of filtered demand)."
    )
    with st.expander("View Role Category Counts", expanded=False):
        st.dataframe(
            role_df.rename(
                columns={
                    "role_category": "Role Category",
                    "posting_count": "Postings",
                    "share_pct": "Share (%)",
                }
            ),
            hide_index=True,
            width="stretch",
        )

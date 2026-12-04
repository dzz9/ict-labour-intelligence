from __future__ import annotations

from typing import Any

import altair as alt
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.employer_trends import (
    fetch_employer_hiring_trends,
    fetch_market_weekly_volume,
    fetch_top_employers,
)

WIDGET_META = {
    "id": "shared_employer_trends",
    "title": "Hiring Volume Trends by Employers & Top Hiring Companies",
    "subtitle": "Shared intelligence tracking active employers, company posting rankings, and weekly hiring velocity.",
    "default_span": "full",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render shared employer hiring volume trends and company posting rankings."""
    view_prefix = st.session_state.get("selected_view", "shared")

    top_emp_df = fetch_top_employers(filters, limit=15, exclude_unknown=True, dsn=dsn)
    emp_trend_df = fetch_employer_hiring_trends(filters, top_n_employers=6, max_weeks=12, dsn=dsn)
    market_vol_df = fetch_market_weekly_volume(filters, max_weeks=12, dsn=dsn)

    if top_emp_df.empty and market_vol_df.empty:
        st.info("No employer hiring records match the active sidebar filters.")
        return

    col_rank, col_trend = st.columns([1, 1])

    with col_rank:
        st.markdown("##### Top Hiring Employers (Ranked by Postings)")
        if top_emp_df.empty:
            st.caption("No named employers found for the current filter selection.")
        else:
            rank_chart = (
                alt.Chart(top_emp_df.head(12))
                .mark_bar(cornerRadiusEnd=4, color="#2563eb")
                .encode(
                    x=alt.X("posting_count:Q", title="Job Postings"),
                    y=alt.Y(
                        "company_name:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelLimit=210),
                    ),
                    tooltip=[
                        alt.Tooltip("company_name:N", title="Employer"),
                        alt.Tooltip("posting_count:Q", title="Total Postings"),
                        alt.Tooltip("active_postings:Q", title="Active Postings"),
                        alt.Tooltip("role_diversity:Q", title="Role Categories"),
                        alt.Tooltip("median_salary:Q", title="Median Salary (RM)", format=",.0f"),
                    ],
                )
                .properties(height=max(280, len(top_emp_df.head(12)) * 24))
            )
            st.altair_chart(rank_chart, width="stretch")

    with col_trend:
        trend_view = st.segmented_control(
            "Hiring Trend Breakdown",
            options=["By Top Employers", "Overall Market Velocity"],
            default="By Top Employers",
            key=f"{view_prefix}_emp_trend_mode",
        )
        if trend_view == "By Top Employers" and not emp_trend_df.empty:
            emp_chart = (
                alt.Chart(emp_trend_df)
                .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
                .encode(
                    x=alt.X("week_start:T", title="Week Starting"),
                    y=alt.Y("posting_count:Q", title="Weekly Postings"),
                    color=alt.Color(
                        "company_name:N",
                        title="Employer",
                        legend=alt.Legend(orient="bottom", columns=2),
                    ),
                    tooltip=[
                        alt.Tooltip("week_start:T", title="Week Starting", format="%Y-%m-%d"),
                        alt.Tooltip("company_name:N", title="Employer"),
                        alt.Tooltip("posting_count:Q", title="Postings"),
                    ],
                )
                .properties(height=280)
            )
            st.altair_chart(emp_chart, width="stretch")
        elif not market_vol_df.empty:
            mkt_chart = (
                alt.Chart(market_vol_df)
                .mark_area(
                    line={"color": "#0f766e", "strokeWidth": 2.5},
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color="rgba(15, 118, 110, 0.40)", offset=0),
                            alt.GradientStop(color="rgba(15, 118, 110, 0.04)", offset=1),
                        ],
                        x1=1,
                        x2=1,
                        y1=1,
                        y2=0,
                    ),
                    point=True,
                )
                .encode(
                    x=alt.X("week_start:T", title="Week Starting"),
                    y=alt.Y("posting_count:Q", title="Total Market Postings"),
                    tooltip=[
                        alt.Tooltip("week_start:T", title="Week Starting", format="%Y-%m-%d"),
                        alt.Tooltip("posting_count:Q", title="Postings"),
                        alt.Tooltip("employer_count:Q", title="Distinct Employers"),
                    ],
                )
                .properties(height=280)
            )
            st.altair_chart(mkt_chart, width="stretch")

    if not top_emp_df.empty:
        with st.expander("View Employer Ranking Details Table", expanded=False):
            display_df = top_emp_df.copy()
            display_df["median_salary"] = display_df["median_salary"].map(
                lambda v: f"RM {v:,.0f}" if v == v and v is not None else "Undisclosed"
            )
            st.dataframe(
                display_df.rename(
                    columns={
                        "company_name": "Employer",
                        "posting_count": "Postings",
                        "active_postings": "Active",
                        "role_diversity": "ICT Role Categories",
                        "median_salary": "Median Monthly Salary",
                    }
                ),
                hide_index=True,
                width="stretch",
            )

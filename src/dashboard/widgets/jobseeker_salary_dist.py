from __future__ import annotations

from typing import Any

import altair as alt
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.salary_distributions import (
    fetch_salary_distribution_by_experience,
    fetch_salary_distribution_by_role,
    fetch_salary_posting_records,
)

WIDGET_META = {
    "id": "jobseeker_salary_dist",
    "title": "Salary Range Distribution (MYR / Month)",
    "subtitle": "Median, interquartile (P25-P75), and min-max monthly compensation across roles and seniority.",
    "default_span": "half",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render salary range distribution charts across ICT roles and seniority levels."""
    records_df = fetch_salary_posting_records(filters, dsn=dsn)
    if records_df.empty:
        st.info("No postings with disclosed salaries match the current filter selection.")
        return

    median_overall = float(records_df["salary_midpoint"].median())
    p25_overall = float(records_df["salary_midpoint"].quantile(0.25))
    p75_overall = float(records_df["salary_midpoint"].quantile(0.75))

    m1, m2 = st.columns(2)
    with m1:
        st.metric("Median Disclosed Salary", f"RM {median_overall:,.0f}/mo")
    with m2:
        st.metric(
            "Interquartile Band (P25–P75)",
            f"RM {p25_overall:,.0f} – {p75_overall:,.0f}",
            delta=f"{len(records_df)} postings w/ salary",
            delta_color="off",
        )

    tab_role, tab_exp, tab_hist = st.tabs(["By Role Category", "By Experience Level", "Midpoint Histogram"])

    with tab_role:
        role_sal_df = fetch_salary_distribution_by_role(filters, dsn=dsn)
        if not role_sal_df.empty:
            minmax_rule = (
                alt.Chart(role_sal_df)
                .mark_rule(color="#94a3b8", strokeWidth=2)
                .encode(
                    x=alt.X("min_salary:Q", title="Monthly Salary (RM)"),
                    x2="max_salary:Q",
                    y=alt.Y("role_category:N", sort="-x", title=None, axis=alt.Axis(labelLimit=185)),
                )
            )
            iqr_bar = (
                alt.Chart(role_sal_df)
                .mark_bar(height=12, cornerRadius=3, color="#3b82f6")
                .encode(
                    x="p25_salary:Q",
                    x2="p75_salary:Q",
                    y=alt.Y("role_category:N", sort="-x"),
                    tooltip=[
                        alt.Tooltip("role_category:N", title="Role Category"),
                        alt.Tooltip("disclosed_count:Q", title="Disclosed Postings"),
                        alt.Tooltip("min_salary:Q", title="Min (RM)", format=",.0f"),
                        alt.Tooltip("p25_salary:Q", title="P25 (RM)", format=",.0f"),
                        alt.Tooltip("median_salary:Q", title="Median (RM)", format=",.0f"),
                        alt.Tooltip("p75_salary:Q", title="P75 (RM)", format=",.0f"),
                        alt.Tooltip("max_salary:Q", title="Max (RM)", format=",.0f"),
                    ],
                )
            )
            med_tick = (
                alt.Chart(role_sal_df)
                .mark_point(filled=True, size=90, color="#0f172a", shape="diamond")
                .encode(
                    x="median_salary:Q",
                    y=alt.Y("role_category:N", sort="-x"),
                )
            )
            st.altair_chart(
                (minmax_rule + iqr_bar + med_tick).properties(height=max(240, len(role_sal_df) * 36)),
                width="stretch",
            )

    with tab_exp:
        exp_sal_df = fetch_salary_distribution_by_experience(filters, dsn=dsn)
        if not exp_sal_df.empty:
            exp_rule = (
                alt.Chart(exp_sal_df)
                .mark_rule(color="#94a3b8", strokeWidth=2)
                .encode(
                    x=alt.X("min_salary:Q", title="Monthly Salary (RM)"),
                    x2="max_salary:Q",
                    y=alt.Y("seniority_level:N", sort="-x", title=None),
                )
            )
            exp_iqr = (
                alt.Chart(exp_sal_df)
                .mark_bar(height=12, cornerRadius=3, color="#0d9488")
                .encode(
                    x="p25_salary:Q",
                    x2="p75_salary:Q",
                    y=alt.Y("seniority_level:N", sort="-x"),
                    tooltip=[
                        alt.Tooltip("seniority_level:N", title="Experience Level"),
                        alt.Tooltip("disclosed_count:Q", title="Postings"),
                        alt.Tooltip("p25_salary:Q", title="P25 (RM)", format=",.0f"),
                        alt.Tooltip("median_salary:Q", title="Median (RM)", format=",.0f"),
                        alt.Tooltip("p75_salary:Q", title="P75 (RM)", format=",.0f"),
                    ],
                )
            )
            exp_med = (
                alt.Chart(exp_sal_df)
                .mark_point(filled=True, size=90, color="#0f172a", shape="diamond")
                .encode(x="median_salary:Q", y=alt.Y("seniority_level:N", sort="-x"))
            )
            st.altair_chart(
                (exp_rule + exp_iqr + exp_med).properties(height=max(240, len(exp_sal_df) * 36)),
                width="stretch",
            )

    with tab_hist:
        hist = (
            alt.Chart(records_df)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3, color="#6366f1")
            .encode(
                x=alt.X("salary_midpoint:Q", bin=alt.Bin(maxbins=15), title="Monthly Salary Midpoint (RM)"),
                y=alt.Y("count():Q", title="Postings"),
                tooltip=[alt.Tooltip("count():Q", title="Postings in Band")],
            )
            .properties(height=250)
        )
        st.altair_chart(hist, width="stretch")

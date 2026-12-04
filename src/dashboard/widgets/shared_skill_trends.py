from __future__ import annotations

from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.skill_trends import (
    fetch_surging_decaying_skills,
    fetch_weekly_skill_frequencies,
)

WIDGET_META = {
    "id": "shared_skill_trends",
    "title": "Skill Trend Analysis: Surging vs. Decaying & Weekly Demand",
    "subtitle": "Shared intelligence tracking weekly skill mention trajectories and recent demand momentum.",
    "default_span": "full",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render shared surging/decaying skill momentum and weekly skill demand trend lines."""
    view_prefix = st.session_state.get("selected_view", "shared")
    momentum_df = fetch_surging_decaying_skills(filters, recent_days=14, min_total_mentions=2, dsn=dsn)

    if momentum_df.empty:
        st.info("Not enough skill mention history under the current filters to compute skill trends.")
        return

    surging_df = momentum_df[momentum_df["trend_direction"] == "Surging"]
    decaying_df = momentum_df[momentum_df["trend_direction"] == "Decaying"].sort_values(
        by="momentum_pp", ascending=True
    )

    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    with kpi1:
        st.metric("Surging Skills", f"{len(surging_df)}")
    with kpi2:
        if not surging_df.empty:
            top_s = surging_df.iloc[0]
            st.metric(
                "Fastest Surging",
                str(top_s["skill_name"]),
                delta=f"+{top_s['momentum_pp']:.1f} pp share",
            )
        else:
            st.metric("Fastest Surging", "None", delta="0.0 pp", delta_color="off")
    with kpi3:
        st.metric("Decaying Skills", f"{len(decaying_df)}")
    with kpi4:
        if not decaying_df.empty:
            top_d = decaying_df.iloc[0]
            st.metric(
                "Steepest Decaying",
                str(top_d["skill_name"]),
                delta=f"{top_d['momentum_pp']:.1f} pp share",
            )
        else:
            st.metric("Steepest Decaying", "None", delta="0.0 pp", delta_color="off")

    tab_momentum, tab_weekly = st.tabs(
        ["Surging vs. Decaying Momentum", "Weekly Skill Demand Trend Lines"]
    )

    with tab_momentum:
        ctrl1, ctrl2 = st.columns([2, 1])
        with ctrl1:
            show_mode = st.segmented_control(
                "Momentum Filter",
                options=["Surging & Decaying", "Surging Only", "Decaying Only", "All Tracked Skills"],
                default="Surging & Decaying",
                key=f"{view_prefix}_sd_mode",
                label_visibility="collapsed",
            )
        with ctrl2:
            st.caption("Recent 14-day share % vs. prior baseline share % (percentage points).")

        plot_df = momentum_df.copy()
        if show_mode == "Surging & Decaying":
            plot_df = plot_df[plot_df["trend_direction"].isin(["Surging", "Decaying"])]
        elif show_mode == "Surging Only":
            plot_df = plot_df[plot_df["trend_direction"] == "Surging"]
        elif show_mode == "Decaying Only":
            plot_df = plot_df[plot_df["trend_direction"] == "Decaying"]

        if plot_df.empty:
            plot_df = momentum_df.head(15)
            st.caption("No skills crossed the +/-1.5 pp threshold; showing top tracked skills.")
        else:
            plot_df = pd.concat(
                [
                    plot_df[plot_df["momentum_pp"] >= 0].head(10),
                    plot_df[plot_df["momentum_pp"] < 0].tail(10),
                ],
                ignore_index=True,
            ).drop_duplicates(subset=["skill_name"])

        color_scale = alt.Scale(
            domain=["Surging", "Stable", "Decaying"],
            range=["#16a34a", "#64748b", "#dc2626"],
        )
        zero_rule = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(
            color="#94a3b8", strokeDash=[4, 4]
        ).encode(x="x:Q")

        bars = (
            alt.Chart(plot_df)
            .mark_bar(cornerRadius=4)
            .encode(
                x=alt.X(
                    "momentum_pp:Q",
                    title="Demand Share Change (Percentage Points: Recent 14d vs Prior Period)",
                ),
                y=alt.Y(
                    "skill_name:N",
                    sort=alt.EncodingSortField(field="momentum_pp", order="descending"),
                    title=None,
                ),
                color=alt.Color(
                    "trend_direction:N",
                    scale=color_scale,
                    title="Momentum Status",
                ),
                tooltip=[
                    alt.Tooltip("skill_name:N", title="Skill"),
                    alt.Tooltip("skill_category:N", title="Category"),
                    alt.Tooltip("trend_direction:N", title="Trend"),
                    alt.Tooltip("recent_share_pct:Q", title="Recent Share (%)", format=".1f"),
                    alt.Tooltip("prior_share_pct:Q", title="Prior Share (%)", format=".1f"),
                    alt.Tooltip("momentum_pp:Q", title="Delta (pp)", format="+.1f"),
                    alt.Tooltip("total_mentions:Q", title="Total Mentions"),
                ],
            )
            .properties(height=max(260, len(plot_df) * 26))
        )
        st.altair_chart(bars + zero_rule, width="stretch")

    with tab_weekly:
        all_tracked_skills = momentum_df.sort_values("total_mentions", ascending=False)[
            "skill_name"
        ].tolist()
        default_trend_skills = all_tracked_skills[:5]

        w_col1, w_col2 = st.columns([3, 1])
        with w_col1:
            chosen_skills = st.multiselect(
                "Skills to Plot Weekly",
                options=all_tracked_skills,
                default=default_trend_skills,
                key=f"{view_prefix}_weekly_skills_sel",
            )
        with w_col2:
            metric_choice = st.selectbox(
                "Y-Axis Metric",
                options=["Mention Count", "Share of Postings (%)"],
                key=f"{view_prefix}_weekly_metric",
            )

        weekly_df = fetch_weekly_skill_frequencies(
            filters,
            selected_skills=chosen_skills or default_trend_skills,
            max_weeks=12,
            dsn=dsn,
        )
        if weekly_df.empty:
            st.info("No weekly timeline records available for the selected skills.")
        else:
            y_field = (
                "mention_count:Q"
                if metric_choice == "Mention Count"
                else "weekly_share_pct:Q"
            )
            y_title = (
                "Weekly Posting Mentions"
                if metric_choice == "Mention Count"
                else "Weekly Posting Share (%)"
            )
            line_chart = (
                alt.Chart(weekly_df)
                .mark_line(point=True, strokeWidth=2.5)
                .encode(
                    x=alt.X("week_start:T", title="Week Starting"),
                    y=alt.Y(y_field, title=y_title),
                    color=alt.Color("skill_name:N", title="Skill"),
                    tooltip=[
                        alt.Tooltip("week_start:T", title="Week Starting", format="%Y-%m-%d"),
                        alt.Tooltip("skill_name:N", title="Skill"),
                        alt.Tooltip("mention_count:Q", title="Mentions"),
                        alt.Tooltip("weekly_postings:Q", title="Total Weekly Postings"),
                        alt.Tooltip("weekly_share_pct:Q", title="Weekly Share (%)", format=".1f"),
                    ],
                )
                .properties(height=320)
            )
            st.altair_chart(line_chart, width="stretch")

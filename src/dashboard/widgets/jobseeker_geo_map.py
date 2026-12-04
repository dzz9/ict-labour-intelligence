from __future__ import annotations

from typing import Any

import altair as alt
import pydeck as pdk
import streamlit as st

from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.location_density import fetch_location_posting_density

WIDGET_META = {
    "id": "jobseeker_geo_map",
    "title": "Geographic Posting Density Map",
    "subtitle": "Spatial concentration of ICT job openings across Malaysian states and technology hubs.",
    "default_span": "full",
}

CARTO_POSITRON_STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render PyDeck geographic posting density map of Malaysia alongside state/hub rankings."""
    loc_df = fetch_location_posting_density(filters, dsn=dsn)
    if loc_df.empty:
        st.info("No geographic posting records match the active filters.")
        return

    mapped_df = loc_df.dropna(subset=["lat", "lon"]).copy()
    mapped_df["median_salary_str"] = mapped_df["median_salary"].map(
        lambda v: f"RM {v:,.0f}" if v == v and v is not None else "Undisclosed"
    )

    map_col, bar_col = st.columns([3, 2])

    with map_col:
        if mapped_df.empty:
            st.info("Filtered postings do not contain mappable Malaysian city/state coordinates.")
        else:
            max_cnt = max(int(mapped_df["posting_count"].max()), 1)
            mapped_df["fill_r"] = mapped_df["posting_count"].map(
                lambda c: int(37 + (c / max_cnt) * 183)
            )
            mapped_df["fill_g"] = mapped_df["posting_count"].map(
                lambda c: int(99 - (c / max_cnt) * 60)
            )
            mapped_df["fill_b"] = mapped_df["posting_count"].map(
                lambda c: int(235 - (c / max_cnt) * 160)
            )

            layer = pdk.Layer(
                "ScatterplotLayer",
                data=mapped_df,
                get_position="[lon, lat]",
                get_radius="radius_m",
                get_fill_color="[fill_r, fill_g, fill_b, 185]",
                get_line_color="[15, 23, 42, 220]",
                line_width_min_pixels=1,
                pickable=True,
                auto_highlight=True,
            )

            view_state = pdk.ViewState(
                latitude=3.65,
                longitude=104.2,
                zoom=5.3,
                pitch=0,
            )

            deck = pdk.Deck(
                map_style=CARTO_POSITRON_STYLE,
                initial_view_state=view_state,
                layers=[layer],
                tooltip={
                    "html": (
                        "<b>{location_label}</b><br/>"
                        "Postings: <b>{posting_count}</b><br/>"
                        "Active Employers: <b>{employer_count}</b><br/>"
                        "Median Salary: <b>{median_salary_str}</b>"
                    ),
                    "style": {
                        "backgroundColor": "#0f172a",
                        "color": "#f8fafc",
                        "fontSize": "12px",
                        "borderRadius": "6px",
                    },
                },
            )
            st.pydeck_chart(deck, width="stretch", height=360)

    with bar_col:
        st.markdown("##### Top Malaysian ICT Hubs")
        hub_df = loc_df[loc_df["state"] != "Unknown"].head(12)
        if not hub_df.empty:
            hub_chart = (
                alt.Chart(hub_df)
                .mark_bar(cornerRadiusEnd=4, color="#2563eb")
                .encode(
                    x=alt.X("posting_count:Q", title="Postings"),
                    y=alt.Y(
                        "location_label:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelLimit=175),
                    ),
                    tooltip=[
                        alt.Tooltip("location_label:N", title="Hub / State"),
                        alt.Tooltip("posting_count:Q", title="Postings"),
                        alt.Tooltip("employer_count:Q", title="Employers"),
                    ],
                )
                .properties(height=340)
            )
            st.altair_chart(hub_chart, width="stretch")

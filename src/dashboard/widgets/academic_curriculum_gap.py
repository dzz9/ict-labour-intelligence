from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from analytics.curriculum_syllabus import (
    list_programmes,
    parse_uploaded_syllabus_content,
    save_programme_syllabus,
)
from analytics.db import DB_DSN, FilterCriteria
from analytics.gap_match.syllabus_gap import evaluate_syllabus_gap
from dashboard.modules.sidebar_filters import get_cached_filter_metadata
from dashboard.widgets.academic_syllabus_input import invalidate_programme_editor_state

WIDGET_META = {
    "id": "academic_curriculum_gap",
    "title": "Syllabus-Skill Comparison & Curriculum Gap Indicator",
    "subtitle": "Compare academic programme syllabus coverage against live ICT market skill demand.",
    "default_span": "full",
}


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render Syllabus-Skill Comparison Mode toggle, empty-syllabus safeguard prompt, and Gap Indicator Table."""
    programmes = list_programmes(dsn=dsn)
    non_empty_progs = [p["programme_name"] for p in programmes if int(p.get("covered_count", 0)) > 0]

    pending_prog = st.session_state.pop("acad_pending_selected_programme", None)
    if pending_prog is not None:
        st.session_state["acad_selected_programme"] = pending_prog

    if "acad_selected_programme" not in st.session_state:
        st.session_state["acad_selected_programme"] = non_empty_progs[0] if non_empty_progs else ""
    elif (
        st.session_state["acad_selected_programme"] not in non_empty_progs
        and non_empty_progs
    ):
        st.session_state["acad_selected_programme"] = non_empty_progs[0]

    hdr_col1, hdr_col2 = st.columns([2, 2])
    with hdr_col1:
        compare_mode = st.toggle(
            "Enable Syllabus-Skill Comparison Mode",
            key="acad_syllabus_compare_toggle",
            help="Evaluates whether a syllabus-skill list is available before comparing against market demand.",
        )
    with hdr_col2:
        if compare_mode and non_empty_progs:
            st.selectbox(
                "Target Academic Programme",
                options=non_empty_progs,
                key="acad_selected_programme",
            )

    if not compare_mode:
        st.info(
            "Toggle **Enable Syllabus-Skill Comparison Mode** above to evaluate curriculum alignment "
            "and identify missing high-demand market skills."
        )
        return

    selected_prog = st.session_state.get("acad_selected_programme") or None
    report = evaluate_syllabus_gap(selected_prog, filters=filters, top_market_limit=50, dsn=dsn)

    if not report.syllabus_available:
        st.warning(
            f"**Syllabus Skill List Required:** {report.prompt_message}"
        )
        prompt_col1, prompt_col2 = st.columns([1, 1])

        with prompt_col1:
            st.markdown("##### Option 1: Upload Syllabus File Now")
            quick_file = st.file_uploader(
                "Upload CSV, Excel (.xlsx), JSON, or TXT syllabus",
                type=["csv", "tsv", "xlsx", "xls", "json", "txt", "md"],
                key="acad_gap_quick_upload",
            )
            quick_prog_name = st.text_input(
                "Programme Name",
                value="Bachelor of Computer Science (Hons)",
                key="acad_gap_quick_prog_name",
            )
            if quick_file is not None:
                parsed = parse_uploaded_syllabus_content(
                    quick_file.name,
                    quick_file.getvalue(),
                    dsn=dsn,
                )
                if parsed["matched_skill_ids"]:
                    st.caption(
                        f"Detected **{len(parsed['matched_skill_ids'])}** skills: "
                        + ", ".join(parsed["matched_skill_names"][:10])
                        + ("..." if len(parsed["matched_skill_names"]) > 10 else "")
                    )
                    if st.button("Save Uploaded Syllabus & Compare", type="primary", key="btn_quick_save_upload"):
                        target_name = quick_prog_name.strip() or parsed["suggested_programme"]
                        save_programme_syllabus(target_name, parsed["matched_skill_ids"], dsn=dsn)
                        get_cached_filter_metadata.clear()
                        invalidate_programme_editor_state(target_name)
                        st.session_state["syllabus_last_saved_programme"] = target_name
                        st.session_state["acad_pending_selected_programme"] = target_name
                        st.rerun()
                else:
                    st.error(
                        "The uploaded file contained 0 recognized ICT skills. "
                        "Please upload a non-empty syllabus or map skills manually in the Syllabus Coverage Input widget."
                    )

        with prompt_col2:
            if report.available_programmes:
                st.markdown("##### Option 2: Select Existing Programme")
                chosen_existing = st.selectbox(
                    "Available Programmes with Mapped Skills",
                    options=report.available_programmes,
                    key="acad_gap_pick_existing",
                )
                if st.button("Activate Selected Programme", type="primary", key="btn_activate_existing_prog"):
                    st.session_state["acad_selected_programme"] = chosen_existing
                    st.rerun()
            else:
                st.markdown("##### Option 2: Map Skills Manually")
                st.caption(
                    "Use the **Input Syllabus-Skills Coverage** panel in this view to select covered skills "
                    "by category and save your programme syllabus to `curriculum_skills`."
                )
        return

    # Valid non-empty syllabus available: render KPI summary and Gap Indicator Table
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric(
            "Market Skill Coverage",
            f"{report.market_skill_coverage_pct:.1f}%",
            help="Percentage of demanded market skills covered in the selected syllabus.",
        )
    with k2:
        st.metric(
            "Demand-Weighted Coverage",
            f"{report.demand_weighted_coverage_pct:.1f}%",
            help="Share of total job posting skill mentions covered by the syllabus.",
        )
    with k3:
        st.metric("Aligned Market Skills", f"{len(report.aligned_market_skills)}")
    with k4:
        st.metric("Curriculum Gaps Found", f"{len(report.missing_market_skills)}")

    if report.indicator_table.empty:
        st.info("No market skill mentions match the active sidebar filters.")
        return

    filter_choice = st.segmented_control(
        "Filter Indicator Rows",
        options=[
            "All Demanded Skills",
            "Curriculum Gaps Only",
            "Covered Skills Only",
            "Zero-Demand Syllabus Skills",
        ],
        default="All Demanded Skills",
        key="acad_gap_table_filter",
    )

    if filter_choice == "Zero-Demand Syllabus Skills":
        if not report.low_demand_syllabus_skills:
            st.success("Every skill in this programme syllabus appears in current market postings.")
        else:
            st.caption(
                "Skills covered in the syllabus that currently have 0 mentions in the filtered job market:"
            )
            st.dataframe(
                pd.DataFrame({"Syllabus Skill (0 Filtered Postings)": report.low_demand_syllabus_skills}),
                hide_index=True,
                width="stretch",
            )
        return

    table_df = report.indicator_table.copy()
    if filter_choice == "Curriculum Gaps Only":
        table_df = table_df[~table_df["covered"]]
    elif filter_choice == "Covered Skills Only":
        table_df = table_df[table_df["covered"]]

    st.dataframe(
        table_df,
        hide_index=True,
        width="stretch",
        column_config={
            "rank": st.column_config.NumberColumn("Demand Rank", format="#%d"),
            "skill_name": st.column_config.TextColumn("Skill"),
            "skill_category": st.column_config.TextColumn("Category"),
            "mention_count": st.column_config.NumberColumn("Postings"),
            "share_pct": st.column_config.ProgressColumn(
                "Market Share (%)",
                min_value=0.0,
                max_value=100.0,
                format="%.1f%%",
            ),
            "trend_direction": st.column_config.TextColumn("Demand Trend"),
            "covered": st.column_config.CheckboxColumn("In Syllabus"),
            "gap_indicator": st.column_config.TextColumn("Curriculum Gap Indicator"),
        },
    )

    csv_bytes = report.indicator_table.to_csv(index=False).encode("utf-8")
    st.download_button(
        label=f"Export Gap Report ({report.programme_name}) as CSV",
        data=csv_bytes,
        file_name=f"curriculum_gap_{str(report.programme_name).lower().replace(' ', '_')}.csv",
        mime="text/csv",
        key="btn_export_gap_csv",
    )

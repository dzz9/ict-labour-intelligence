from __future__ import annotations

from pathlib import Path
import sys

_SRC_DIR = str(Path(__file__).resolve().parents[1])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import streamlit as st

from dashboard.modules.layout_manager import (
    render_arranged_widgets,
    render_layout_customizer_popover,
)
from dashboard.modules.sidebar_filters import render_sidebar_filters

VIEW_LABELS: dict[str, str] = {
    "academic_planner": "Academic Planner",
    "job_seeker": "Job Seeker",
}


def _select_view(view_key: str) -> None:
    """Set the active dashboard view in session state."""
    st.session_state["selected_view"] = view_key
    st.session_state["top_right_view_switcher"] = view_key


def render_first_launch_selector() -> None:
    """Render first-launch onboarding screen allowing selection between Academic Planner and Job Seeker views."""
    st.markdown(
        """
        <div style="text-align: center; padding: 1.5rem 0 1rem 0;">
            <h1 style="margin-bottom: 0.4rem;">ICT Labour Market Intelligence Dashboard</h1>
            <p style="font-size: 1.08rem; color: #64748b;">
                Real-time Malaysian ICT hiring trends, skill demand trajectories, curriculum alignment, and career readiness analytics.
            </p>
            <p style="font-weight: 600; margin-top: 1rem;">Select your workspace view to get started:</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, col_acad, col_js, _ = st.columns([0.4, 2.6, 2.6, 0.4])

    with col_acad:
        with st.container(border=True):
            st.markdown("### Academic Planner View")
            st.markdown(
                """
                Designed for university & polytechnic curriculum committees:
                - **Syllabus-Skill Comparison Mode** with empty-list safeguard
                - **Curriculum Gap Indicator Tables** & coverage metrics
                - **Syllabus-Skills Coverage Input** & file upload (`CSV`, `XLSX`, `JSON`, `TXT`)
                - **Skill Ranking Bar Charts** & **Role Category Donut Charts**
                - **Employer Hiring Volume** & **Surging / Decaying Skill Trends**
                """
            )
            if st.button(
                "Launch Academic Planner View",
                type="primary",
                width="stretch",
                key="btn_launch_academic",
            ):
                _select_view("academic_planner")
                st.rerun()

    with col_js:
        with st.container(border=True):
            st.markdown("### Job Seeker Explorer View")
            st.markdown(
                """
                Designed for ICT graduates, practitioners, and career switchers:
                - **Personal Skill-Gap Analysis** (`>=80%` Well Matched vs. next skills ranked by frequency)
                - **User Skill Match Meters** & **Required Skill Percentages**
                - **Salary Range Distribution Charts** (`MYR/month`)
                - **Geographic Posting Density Maps** across Malaysia
                - **Role Comparison Tool**, **Employer Volume** & **Skill Trends**
                """
            )
            if st.button(
                "Launch Job Seeker View",
                type="primary",
                width="stretch",
                key="btn_launch_job_seeker",
            ):
                _select_view("job_seeker")
                st.rerun()


def render_top_header(active_view: str) -> str:
    """Render main dashboard title, layout arranger, and top-right view switcher."""
    title_col, arrange_col, switcher_col = st.columns([5.0, 1.5, 2.5], vertical_alignment="center")

    with title_col:
        view_title = (
            "Academic Planner Intelligence"
            if active_view == "academic_planner"
            else "Job Seeker Market Explorer"
        )
        st.markdown(f"## {view_title}")

    with arrange_col:
        render_layout_customizer_popover(active_view)

    with switcher_col:
        if st.session_state.get("top_right_view_switcher") != active_view:
            st.session_state["top_right_view_switcher"] = active_view

        chosen = st.segmented_control(
            "Switch View",
            options=list(VIEW_LABELS.keys()),
            format_func=lambda k: VIEW_LABELS[k],
            selection_mode="single",
            key="top_right_view_switcher",
            label_visibility="collapsed",
            width="stretch",
        )
        if chosen and chosen != active_view:
            st.session_state["selected_view"] = chosen
            st.rerun()

    return str(st.session_state["selected_view"])


st.set_page_config(
    page_title="ICT Labour Market Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

if "selected_view" not in st.session_state:
    st.session_state["selected_view"] = None

_active_view = st.session_state["selected_view"]
if _active_view is None:
    render_first_launch_selector()
else:
    _active_view = render_top_header(_active_view)
    _filters, _meta = render_sidebar_filters(active_view=_active_view)
    st.divider()
    render_arranged_widgets(view_name=_active_view, filters=_filters, meta=_meta)

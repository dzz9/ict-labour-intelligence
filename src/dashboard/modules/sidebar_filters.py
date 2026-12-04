from __future__ import annotations

from typing import Any

import streamlit as st

from analytics.db import (
    FilterCriteria,
    count_filtered_postings,
    fetch_filter_metadata,
)
from common.config import load_config

_CONFIG = load_config()
FILTER_CACHE_TTL = _CONFIG.getint("dashboard", "filter_cache_ttl", fallback=120)


@st.cache_data(ttl=FILTER_CACHE_TTL, show_spinner=False)
def get_cached_filter_metadata(dsn: str | None = None) -> dict[str, Any]:
    """Cached lookup of available filter dimensions from PostgreSQL."""
    return fetch_filter_metadata(dsn)


def _init_filter_session_state(salary_bounds: tuple[int, int]) -> None:
    """Initialize sidebar filter keys in Streamlit session state so selections persist."""
    defaults: dict[str, Any] = {
        "flt_salary_range": salary_bounds,
        "flt_include_undisclosed_salary": True,
        "flt_role_categories": [],
        "flt_states": [],
        "flt_cities": [],
        "flt_experience_levels": [],
        "flt_employment_types": [],
        "flt_companies": [],
        "flt_required_skills": [],
        "flt_active_only": False,
        "personal_skills": [],
    }
    for key, default_val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default_val


def reset_sidebar_filters(salary_bounds: tuple[int, int], all_skill_names: list[str] | None = None) -> None:
    """Reset all market filter controls in session state back to defaults."""
    st.session_state["flt_salary_range"] = salary_bounds
    st.session_state["flt_include_undisclosed_salary"] = True
    st.session_state["flt_role_categories"] = []
    st.session_state["flt_states"] = []
    st.session_state["flt_cities"] = []
    st.session_state["flt_experience_levels"] = []
    st.session_state["flt_employment_types"] = []
    st.session_state["flt_companies"] = []
    st.session_state["flt_required_skills"] = []
    st.session_state["flt_active_only"] = False
    if all_skill_names:
        for sk in all_skill_names:
            chk_key = f"mkt_skill_chk_{sk}"
            if chk_key in st.session_state:
                st.session_state[chk_key] = False


def sync_personal_skill_checkbox(skill_name: str) -> None:
    """Synchronize an individual personal skill checkbox with st.session_state['personal_skills']."""
    chk_key = f"pers_skill_chk_{skill_name}"
    checked = bool(st.session_state.get(chk_key, False))
    current = set(st.session_state.get("personal_skills", []))
    if checked:
        current.add(skill_name)
    else:
        current.discard(skill_name)
    st.session_state["personal_skills"] = sorted(current)


def set_personal_skills(skills: list[str], all_skill_names: list[str]) -> None:
    """Bulk update personal skills checklist state and mirror onto checkbox keys."""
    selected = set(skills)
    st.session_state["personal_skills"] = sorted(selected)
    for sk in all_skill_names:
        st.session_state[f"pers_skill_chk_{sk}"] = sk in selected


def sync_market_skill_checkbox(skill_name: str) -> None:
    """Synchronize an individual market filter skill checkbox with flt_required_skills."""
    chk_key = f"mkt_skill_chk_{skill_name}"
    checked = bool(st.session_state.get(chk_key, False))
    current = set(st.session_state.get("flt_required_skills", []))
    if checked:
        current.add(skill_name)
    else:
        current.discard(skill_name)
    st.session_state["flt_required_skills"] = sorted(current)


def render_sidebar_filters(active_view: str, dsn: str | None = None) -> tuple[FilterCriteria, dict[str, Any]]:
    """Render sidebar filter controls and return active FilterCriteria + metadata."""
    meta = get_cached_filter_metadata(dsn)
    salary_bounds: tuple[int, int] = meta["salary_bounds"]
    all_skills: list[dict[str, Any]] = meta["skills"]
    all_skill_names = [s["skill_name"] for s in all_skills]

    _init_filter_session_state(salary_bounds)

    # Clamp stored salary range if DB bounds changed
    cur_min, cur_max = st.session_state["flt_salary_range"]
    b_min, b_max = salary_bounds
    if cur_min < b_min or cur_max > b_max or cur_min > cur_max:
        st.session_state["flt_salary_range"] = salary_bounds

    with st.sidebar:
        st.markdown("### Market Filters")

        top_col1, top_col2 = st.columns([1, 1])
        with top_col1:
            if st.button("Reset Filters", width="stretch", key="btn_reset_filters"):
                reset_sidebar_filters(salary_bounds, all_skill_names)
                st.rerun()
        with top_col2:
            active_only = st.toggle(
                "Active only",
                key="flt_active_only",
                help="Show only postings currently flagged as active.",
            )

        # 1. Salary Range
        st.markdown("#### Salary Range (MYR / Month)")
        sal_min, sal_max = st.slider(
            "Monthly Salary Range (RM)",
            min_value=b_min,
            max_value=max(b_max, b_min + 500),
            step=500,
            key="flt_salary_range",
            label_visibility="collapsed",
        )
        include_undisclosed = st.checkbox(
            "Include postings without disclosed salary",
            key="flt_include_undisclosed_salary",
        )

        # 2. Role Category
        role_categories = st.multiselect(
            "Role Category",
            options=meta["role_categories"],
            key="flt_role_categories",
            placeholder="All ICT role categories",
        )

        # 3. Location (State & City)
        states = st.multiselect(
            "State / Territory",
            options=meta["states"],
            key="flt_states",
            placeholder="All Malaysian states",
        )
        if states:
            available_cities = sorted(
                {c for st_name in states for c in meta["cities_by_state"].get(st_name, [])}
            )
        else:
            available_cities = sorted(
                {c for cities_list in meta["cities_by_state"].values() for c in cities_list}
            )
        # Prune stale cities if state filter narrowed
        valid_selected_cities = [c for c in st.session_state["flt_cities"] if c in available_cities]
        if valid_selected_cities != st.session_state["flt_cities"]:
            st.session_state["flt_cities"] = valid_selected_cities

        cities = st.multiselect(
            "City / Hub",
            options=available_cities,
            key="flt_cities",
            placeholder="All cities",
        )

        # 4. Experience Level & Employment Type
        experience_levels = st.multiselect(
            "Experience / Seniority Level",
            options=meta["experience_levels"],
            key="flt_experience_levels",
            placeholder="All experience levels",
        )
        employment_types = st.multiselect(
            "Employment Type",
            options=meta["employment_types"],
            key="flt_employment_types",
            placeholder="All employment types",
        )

        # 5. Company
        companies = st.multiselect(
            "Employer / Company",
            options=meta["companies"],
            key="flt_companies",
            placeholder="All employers",
        )

        # 6. Skill Checklists
        skills_by_cat: dict[str, list[str]] = {}
        for item in all_skills:
            skills_by_cat.setdefault(item["skill_category"], []).append(item["skill_name"])

        st.divider()
        with st.expander(
            f"Filter Postings by Skill ({len(st.session_state['flt_required_skills'])} selected)",
            expanded=False,
        ):
            st.caption("Show postings requiring at least one checked skill:")
            for cat_name, cat_skills in skills_by_cat.items():
                st.markdown(f"**{cat_name}**")
                for sk in cat_skills:
                    chk_key = f"mkt_skill_chk_{sk}"
                    if chk_key not in st.session_state:
                        st.session_state[chk_key] = sk in st.session_state["flt_required_skills"]
                    st.checkbox(
                        sk,
                        key=chk_key,
                        on_change=sync_market_skill_checkbox,
                        args=(sk,),
                    )

        # Personal Skills Checklist (highlighted in Job Seeker view, accessible in both)
        personal_expanded = active_view == "job_seeker"
        st.markdown("#### Personal Skills Checklist")
        st.caption(
            f"**{len(st.session_state['personal_skills'])}** personal skills selected "
            "(used for Job Seeker skill-match & gap analysis)."
        )
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            if st.button("Clear My Skills", width="stretch", key="btn_clear_personal_skills"):
                set_personal_skills([], all_skill_names)
                st.rerun()
        with p_col2:
            if st.button("Sample Profile", width="stretch", key="btn_sample_personal_skills"):
                sample = [
                    s
                    for s in [
                        "Python",
                        "SQL",
                        "Git",
                        "Linux",
                        "AWS",
                        "CI/CD",
                        "Communication",
                        "Problem Solving",
                        "Agile / Scrum",
                    ]
                    if s in all_skill_names
                ]
                set_personal_skills(sample, all_skill_names)
                st.rerun()

        with st.expander("Edit Personal Skills Checklist", expanded=personal_expanded):
            for cat_name, cat_skills in skills_by_cat.items():
                st.markdown(f"**{cat_name}**")
                for sk in cat_skills:
                    chk_key = f"pers_skill_chk_{sk}"
                    if chk_key not in st.session_state:
                        st.session_state[chk_key] = sk in st.session_state["personal_skills"]
                    st.checkbox(
                        sk,
                        key=chk_key,
                        on_change=sync_personal_skill_checkbox,
                        args=(sk,),
                    )

    # Determine whether salary slider is narrowed or undisclosed excluded
    salary_is_narrowed = (sal_min > b_min) or (sal_max < b_max)
    criteria = FilterCriteria(
        salary_min=float(sal_min) if (salary_is_narrowed or not include_undisclosed) else None,
        salary_max=float(sal_max) if (salary_is_narrowed or not include_undisclosed) else None,
        include_undisclosed_salary=bool(include_undisclosed),
        role_categories=tuple(role_categories),
        states=tuple(states),
        cities=tuple(cities),
        experience_levels=tuple(experience_levels),
        employment_types=tuple(employment_types),
        companies=tuple(companies),
        required_skills=tuple(st.session_state["flt_required_skills"]),
        active_only=bool(active_only),
    )

    matched_count = count_filtered_postings(criteria, dsn)
    with st.sidebar:
        st.divider()
        st.metric(
            "Matching Postings",
            f"{matched_count:,}",
            delta=f"of {meta['total_postings']:,} total",
            delta_color="off",
        )

    return criteria, meta

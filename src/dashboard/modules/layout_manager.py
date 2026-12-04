from __future__ import annotations

from dataclasses import asdict, dataclass
import importlib
from types import ModuleType
from typing import Any, Literal

import streamlit as st

from analytics.db import FilterCriteria

SpanType = Literal["half", "full"]


@dataclass
class WidgetDescriptor:
    """Lightweight metadata for a lazy-loaded analytics widget module."""

    widget_id: str
    module_path: str
    label: str
    default_span: SpanType = "full"
    visible: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WidgetDescriptor:
        return cls(
            widget_id=str(data["widget_id"]),
            module_path=str(data["module_path"]),
            label=str(data["label"]),
            default_span="half" if data.get("default_span") == "half" else "full",
            visible=bool(data.get("visible", True)),
        )


# Default widget catalogues per view (modules are imported strictly on demand)
VIEW_WIDGET_CATALOG: dict[str, list[WidgetDescriptor]] = {
    "academic_planner": [
        WidgetDescriptor(
            widget_id="academic_curriculum_gap",
            module_path="dashboard.widgets.academic_curriculum_gap",
            label="Syllabus-Skill Comparison & Curriculum Gap Table",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="academic_skill_ranking",
            module_path="dashboard.widgets.academic_skill_ranking",
            label="Market Skill Demand Ranking",
            default_span="half",
        ),
        WidgetDescriptor(
            widget_id="academic_role_donut",
            module_path="dashboard.widgets.academic_role_donut",
            label="ICT Role Category Donut Chart",
            default_span="half",
        ),
        WidgetDescriptor(
            widget_id="shared_skill_trends",
            module_path="dashboard.widgets.shared_skill_trends",
            label="Skill Demand Trends (Surging & Decaying)",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="shared_employer_trends",
            module_path="dashboard.widgets.shared_employer_trends",
            label="Hiring Volume Trends & Employer Rankings",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="academic_syllabus_input",
            module_path="dashboard.widgets.academic_syllabus_input",
            label="Input Syllabus-Skills Coverage",
            default_span="full",
        ),
    ],
    "job_seeker": [
        WidgetDescriptor(
            widget_id="jobseeker_skill_match",
            module_path="dashboard.widgets.jobseeker_skill_match",
            label="Skill Match Meters & Personal Skill-Gap Analysis",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="jobseeker_required_skills",
            module_path="dashboard.widgets.jobseeker_required_skills",
            label="Required Skill Percentages",
            default_span="half",
        ),
        WidgetDescriptor(
            widget_id="jobseeker_salary_dist",
            module_path="dashboard.widgets.jobseeker_salary_dist",
            label="Salary Range Distributions",
            default_span="half",
        ),
        WidgetDescriptor(
            widget_id="jobseeker_geo_map",
            module_path="dashboard.widgets.jobseeker_geo_map",
            label="Geographic Posting Density Map",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="jobseeker_role_compare",
            module_path="dashboard.widgets.jobseeker_role_compare",
            label="Role-to-Role Skill Comparison Tool",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="shared_skill_trends",
            module_path="dashboard.widgets.shared_skill_trends",
            label="Skill Demand Trends (Surging & Decaying)",
            default_span="full",
        ),
        WidgetDescriptor(
            widget_id="shared_employer_trends",
            module_path="dashboard.widgets.shared_employer_trends",
            label="Hiring Volume Trends & Employer Rankings",
            default_span="full",
        ),
    ],
}


def load_widget_module(module_path: str) -> ModuleType:
    """Dynamically import an analytics widget module only when needed."""
    return importlib.import_module(module_path)


def auto_arrange_widgets(items: list[WidgetDescriptor]) -> list[WidgetDescriptor]:
    """Automatically arrange widgets so half-width widgets pair cleanly into balanced rows."""
    arranged: list[WidgetDescriptor] = []
    pending_half: WidgetDescriptor | None = None
    deferred_full: list[WidgetDescriptor] = []

    for item in items:
        if not item.visible:
            arranged.append(item)
            continue
        if item.default_span == "half":
            if pending_half is None:
                pending_half = item
            else:
                arranged.append(pending_half)
                arranged.append(item)
                pending_half = None
                if deferred_full:
                    arranged.extend(deferred_full)
                    deferred_full.clear()
        else:
            if pending_half is not None:
                deferred_full.append(item)
            else:
                arranged.append(item)

    if pending_half is not None:
        arranged.extend(deferred_full)
        arranged.append(pending_half)
    elif deferred_full:
        arranged.extend(deferred_full)

    return arranged


def build_layout_rows(items: list[WidgetDescriptor]) -> list[list[WidgetDescriptor]]:
    """Group visible widgets in sequence into 1-column (full) or 2-column (paired half) rows."""
    rows: list[list[WidgetDescriptor]] = []
    half_buffer: list[WidgetDescriptor] = []

    for item in items:
        if not item.visible:
            continue
        if item.default_span == "half":
            half_buffer.append(item)
            if len(half_buffer) == 2:
                rows.append(half_buffer)
                half_buffer = []
        else:
            if half_buffer:
                rows.append(half_buffer)
                half_buffer = []
            rows.append([item])

    if half_buffer:
        rows.append(half_buffer)

    return rows


def get_view_layout(view_name: str) -> list[WidgetDescriptor]:
    """Retrieve (or initialize and auto-arrange) the widget layout list for a view."""
    state_key = f"widget_layout_{view_name}"
    if state_key not in st.session_state:
        defaults = [
            WidgetDescriptor(
                widget_id=w.widget_id,
                module_path=w.module_path,
                label=w.label,
                default_span=w.default_span,
                visible=w.visible,
            )
            for w in VIEW_WIDGET_CATALOG.get(view_name, [])
        ]
        arranged = auto_arrange_widgets(defaults)
        st.session_state[state_key] = [w.to_dict() for w in arranged]
    return [WidgetDescriptor.from_dict(d) for d in st.session_state[state_key]]


def save_view_layout(view_name: str, items: list[WidgetDescriptor]) -> None:
    """Persist updated widget order, spans, and visibility into session state."""
    st.session_state[f"widget_layout_{view_name}"] = [w.to_dict() for w in items]


def move_widget(view_name: str, widget_id: str, direction: int) -> None:
    """Move a widget earlier (-1) or later (+1) in the active view's layout."""
    items = get_view_layout(view_name)
    idx = next((i for i, w in enumerate(items) if w.widget_id == widget_id), None)
    if idx is None:
        return
    target_idx = idx + direction
    if 0 <= target_idx < len(items):
        items[idx], items[target_idx] = items[target_idx], items[idx]
        save_view_layout(view_name, items)


def toggle_widget_span(view_name: str, widget_id: str) -> None:
    """Toggle a widget between half-width (2-column) and full-width layout span."""
    items = get_view_layout(view_name)
    for w in items:
        if w.widget_id == widget_id:
            w.default_span = "full" if w.default_span == "half" else "half"
            break
    save_view_layout(view_name, items)


def toggle_widget_visibility(view_name: str, widget_id: str, visible: bool) -> None:
    """Show or hide a widget in the active view."""
    items = get_view_layout(view_name)
    for w in items:
        if w.widget_id == widget_id:
            w.visible = visible
            break
    save_view_layout(view_name, items)


def reset_view_layout(view_name: str) -> None:
    """Restore default auto-arranged widget order and spans for a view."""
    state_key = f"widget_layout_{view_name}"
    if state_key in st.session_state:
        del st.session_state[state_key]
    get_view_layout(view_name)


def render_layout_customizer_popover(view_name: str) -> None:
    """Render top-bar popover allowing users to reorder, resize, hide/show, or auto-arrange widgets."""
    items = get_view_layout(view_name)
    with st.popover("Arrange Widgets", width="stretch"):
        st.markdown("**Customize Widget Layout**")
        st.caption("Reorder panels, switch Half/Full width, or auto-arrange into balanced rows.")

        b1, b2 = st.columns(2)
        with b1:
            if st.button("Auto-Arrange", width="stretch", key=f"btn_auto_arr_{view_name}"):
                save_view_layout(view_name, auto_arrange_widgets(items))
                st.rerun()
        with b2:
            if st.button("Reset Default", width="stretch", key=f"btn_reset_arr_{view_name}"):
                reset_view_layout(view_name)
                st.rerun()

        st.divider()
        for idx, item in enumerate(items):
            c_vis, c_span, c_up, c_dn = st.columns([4.5, 1.5, 1, 1])
            with c_vis:
                new_vis = st.checkbox(
                    item.label,
                    value=item.visible,
                    key=f"vis_{view_name}_{item.widget_id}",
                )
                if new_vis != item.visible:
                    toggle_widget_visibility(view_name, item.widget_id, new_vis)
                    st.rerun()
            with c_span:
                span_lbl = "1/2" if item.default_span == "half" else "Full"
                if st.button(
                    span_lbl,
                    key=f"pop_span_{view_name}_{item.widget_id}",
                    help="Toggle Half vs Full row width",
                    width="stretch",
                ):
                    toggle_widget_span(view_name, item.widget_id)
                    st.rerun()
            with c_up:
                if st.button(
                    "↑",
                    key=f"pop_up_{view_name}_{item.widget_id}",
                    disabled=(idx == 0),
                    help="Move earlier",
                ):
                    move_widget(view_name, item.widget_id, -1)
                    st.rerun()
            with c_dn:
                if st.button(
                    "↓",
                    key=f"pop_dn_{view_name}_{item.widget_id}",
                    disabled=(idx == len(items) - 1),
                    help="Move later",
                ):
                    move_widget(view_name, item.widget_id, 1)
                    st.rerun()


def _render_single_widget_card(
    view_name: str,
    descriptor: WidgetDescriptor,
    index_in_all: int,
    total_count: int,
    filters: FilterCriteria,
    meta: dict[str, Any],
    dsn: str | None,
) -> None:
    """Dynamically load one widget module and render it inside a rearrangeable card container."""
    module = load_widget_module(descriptor.module_path)
    widget_meta: dict[str, Any] = getattr(module, "WIDGET_META", {})
    title = widget_meta.get("title", descriptor.label)
    subtitle = widget_meta.get("subtitle", "")

    with st.container(border=True):
        h_title, h_actions = st.columns([6, 1.8])
        with h_title:
            st.markdown(f"#### {title}")
            if subtitle:
                st.caption(subtitle)
        with h_actions:
            a1, a2, a3 = st.columns(3)
            with a1:
                if st.button(
                    "↑",
                    key=f"card_up_{view_name}_{descriptor.widget_id}",
                    disabled=(index_in_all == 0),
                    help="Move widget up",
                ):
                    move_widget(view_name, descriptor.widget_id, -1)
                    st.rerun()
            with a2:
                if st.button(
                    "↓",
                    key=f"card_dn_{view_name}_{descriptor.widget_id}",
                    disabled=(index_in_all == total_count - 1),
                    help="Move widget down",
                ):
                    move_widget(view_name, descriptor.widget_id, 1)
                    st.rerun()
            with a3:
                span_icon = "⬌" if descriptor.default_span == "half" else "½"
                span_tip = (
                    "Expand to full width"
                    if descriptor.default_span == "half"
                    else "Shrink to half width"
                )
                if st.button(
                    span_icon,
                    key=f"card_span_{view_name}_{descriptor.widget_id}",
                    help=span_tip,
                ):
                    toggle_widget_span(view_name, descriptor.widget_id)
                    st.rerun()

        module.render(filters=filters, meta=meta, dsn=dsn)


def render_arranged_widgets(
    view_name: str,
    filters: FilterCriteria,
    meta: dict[str, Any],
    dsn: str | None = None,
) -> None:
    """Render all visible widgets for the active view according to the arranged row grid."""
    all_items = get_view_layout(view_name)
    idx_lookup = {w.widget_id: idx for idx, w in enumerate(all_items)}
    total_count = len(all_items)

    rows = build_layout_rows(all_items)
    if not rows:
        st.info(
            "All widgets in this view are currently hidden. Click **Arrange Widgets** in the top bar to re-enable panels."
        )
        return

    for row in rows:
        if len(row) == 1:
            w = row[0]
            _render_single_widget_card(
                view_name=view_name,
                descriptor=w,
                index_in_all=idx_lookup[w.widget_id],
                total_count=total_count,
                filters=filters,
                meta=meta,
                dsn=dsn,
            )
        else:
            cols = st.columns(len(row))
            for col, w in zip(cols, row):
                with col:
                    _render_single_widget_card(
                        view_name=view_name,
                        descriptor=w,
                        index_in_all=idx_lookup[w.widget_id],
                        total_count=total_count,
                        filters=filters,
                        meta=meta,
                        dsn=dsn,
                    )

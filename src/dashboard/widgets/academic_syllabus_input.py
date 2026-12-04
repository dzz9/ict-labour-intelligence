from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from analytics.curriculum_syllabus import (
    delete_programme_syllabus,
    ensure_taxonomy_skills_seeded,
    get_programme_skill_mapping,
    list_programmes,
    parse_uploaded_syllabus_content,
    save_programme_syllabus,
)
from analytics.db import DB_DSN, FilterCriteria
from dashboard.modules.sidebar_filters import get_cached_filter_metadata

WIDGET_META = {
    "id": "academic_syllabus_input",
    "title": "Input Syllabus-Skills Coverage",
    "subtitle": "Create, upload, edit, and maintain academic programme skill mappings in curriculum_skills.",
    "default_span": "full",
}


CREATE_MODE = "Create / New Programme"
EDIT_MODE = "Edit Existing Programme"
DEFAULT_NEW_PROGRAMME_NAME = "Bachelor of Computer Science (Hons)"


def invalidate_programme_editor_state(programme_name: str) -> None:
    """Clear cached draft coverage and bump editor revision for a programme across modes."""
    prog_key = (programme_name or "").strip()
    for mode in (CREATE_MODE, EDIT_MODE):
        st.session_state.pop(f"syllabus_draft_cov_{mode}_{prog_key}", None)
        st.session_state.pop(f"syllabus_db_sig_{mode}_{prog_key}", None)
        rev_key = f"syllabus_editor_rev_{mode}_{prog_key}"
        st.session_state[rev_key] = int(st.session_state.get(rev_key, 0)) + 1
    st.session_state.pop(f"syllabus_draft_cov_{prog_key}", None)
    st.session_state.pop("syllabus_active_editor_key", None)
    st.session_state.pop("syllabus_active_view_base", None)


def render(filters: FilterCriteria, meta: dict[str, Any], dsn: str | None = DB_DSN) -> None:
    """Render programme syllabus mapping input, file ingestion, and persistence controls."""
    ensure_taxonomy_skills_seeded(dsn)
    programmes = list_programmes(dsn=dsn)
    existing_names = [p["programme_name"] for p in programmes]

    feedback_msg = st.session_state.pop("syllabus_input_feedback", None)
    if feedback_msg:
        st.success(feedback_msg)

    mode_options = [CREATE_MODE] + ([EDIT_MODE] if existing_names else [])
    if st.session_state.get("syllabus_input_mode") not in mode_options:
        st.session_state["syllabus_input_mode"] = CREATE_MODE

    top_c1, top_c2 = st.columns([1, 2])
    with top_c1:
        edit_mode = st.radio(
            "Programme Action",
            options=mode_options,
            horizontal=True,
            key="syllabus_input_mode",
        )
    with top_c2:
        if edit_mode == EDIT_MODE and existing_names:
            current_sel = st.session_state.get("syllabus_editor_programme_select")
            last_saved = st.session_state.get("syllabus_last_saved_programme")
            if current_sel not in existing_names:
                if last_saved in existing_names:
                    st.session_state["syllabus_editor_programme_select"] = last_saved
                elif "syllabus_editor_programme_select" in st.session_state:
                    del st.session_state["syllabus_editor_programme_select"]
            active_prog = st.selectbox(
                "Select Programme",
                options=existing_names,
                key="syllabus_editor_programme_select",
            )
        else:
            st.session_state.setdefault(
                "syllabus_new_prog_name",
                DEFAULT_NEW_PROGRAMME_NAME,
            )
            active_prog = st.text_input(
                "Academic Programme Name",
                placeholder="e.g., Bachelor of Information Technology (Cybersecurity)",
                key="syllabus_new_prog_name",
            )

    prog_key = (active_prog or "").strip()
    mapping_rows = get_programme_skill_mapping(prog_key, dsn=dsn)
    base_df = pd.DataFrame(mapping_rows)

    # Optional syllabus file upload pre-fill
    with st.expander("Import / Pre-fill Coverage from Syllabus File (CSV, XLSX, JSON, TXT)", expanded=False):
        uploaded = st.file_uploader(
            "Drop a syllabus skill list or course outline document",
            type=["csv", "tsv", "xlsx", "xls", "json", "txt", "md"],
            key="syllabus_input_file_uploader",
        )
        if uploaded is not None:
            parsed = parse_uploaded_syllabus_content(uploaded.name, uploaded.getvalue(), dsn=dsn)
            st.caption(
                f"Matched **{len(parsed['matched_skill_ids'])}** canonical skills from `{uploaded.name}`."
            )
            if parsed["unmatched_items"]:
                st.caption(
                    "Unmatched entries ignored: " + ", ".join(parsed["unmatched_items"][:10])
                )
            if st.button("Save Imported Skills Directly to Programme", type="primary", key="btn_apply_uploaded_syllabus"):
                target_prog = prog_key or parsed["suggested_programme"]
                if not parsed["matched_skill_ids"]:
                    st.error("Cannot save an empty syllabus list—no skills were matched in the uploaded file.")
                else:
                    res = save_programme_syllabus(target_prog, parsed["matched_skill_ids"], dsn=dsn)
                    get_cached_filter_metadata.clear()
                    invalidate_programme_editor_state(target_prog)
                    st.session_state["syllabus_last_saved_programme"] = target_prog
                    st.session_state["acad_pending_selected_programme"] = target_prog
                    st.session_state["syllabus_input_feedback"] = (
                        f"Saved **{res['covered_count']}** covered skills for **{target_prog}**."
                    )
                    st.rerun()

    if base_df.empty:
        st.info("No skills found in the taxonomy catalogue.")
        return

    categories = ["All Categories"] + sorted(base_df["skill_category"].unique().tolist())
    f_col1, f_col2 = st.columns([2, 2])
    with f_col1:
        cat_filter = st.selectbox(
            "Filter Catalogue by Category",
            options=categories,
            key="syllabus_editor_cat_filter",
        )
    with f_col2:
        search_term = st.text_input(
            "Search Skill Name",
            value="",
            placeholder="Type e.g. Python, SQL, AWS...",
            key="syllabus_editor_search",
        )

    db_cov: dict[int, bool] = {
        int(r["skill_id"]): bool(r["covered"]) for _, r in base_df.iterrows()
    }
    db_signature = tuple(sorted(sid for sid, cov in db_cov.items() if cov))

    editor_state_key = f"syllabus_draft_cov_{edit_mode}_{prog_key}"
    db_sig_key = f"syllabus_db_sig_{edit_mode}_{prog_key}"
    rev_key = f"syllabus_editor_rev_{edit_mode}_{prog_key}"

    if (
        editor_state_key not in st.session_state
        or st.session_state.get(db_sig_key) != db_signature
    ):
        st.session_state[editor_state_key] = dict(db_cov)
        st.session_state[db_sig_key] = db_signature
        st.session_state[rev_key] = int(st.session_state.get(rev_key, 0)) + 1

    draft_cov: dict[int, bool] = st.session_state[editor_state_key]
    editor_rev = int(st.session_state.get(rev_key, 0))
    editor_widget_key = f"data_editor_{edit_mode}_{prog_key}_{cat_filter}_{search_term}_{editor_rev}"

    # Snapshot the input table once per mounted editor key to avoid feeding edits back as input data.
    if st.session_state.get("syllabus_active_editor_key") != editor_widget_key:
        st.session_state["syllabus_active_editor_key"] = editor_widget_key
        st.session_state["syllabus_active_view_base"] = dict(draft_cov)

    view_base_cov: dict[int, bool] = st.session_state["syllabus_active_view_base"]
    view_df = base_df.copy()
    view_df["covered"] = view_df["skill_id"].map(lambda sid: view_base_cov.get(int(sid), False))
    if cat_filter != "All Categories":
        view_df = view_df[view_df["skill_category"] == cat_filter]
    if search_term.strip():
        q = search_term.strip().lower()
        view_df = view_df[
            view_df["skill_name"].str.lower().str.contains(q, na=False)
            | view_df["taxonomy_code"].str.lower().str.contains(q, na=False)
        ]

    edited_df = st.data_editor(
        view_df[["skill_id", "covered", "skill_name", "skill_category", "taxonomy_code"]],
        hide_index=True,
        width="stretch",
        height=320,
        disabled=["skill_id", "skill_name", "skill_category", "taxonomy_code"],
        column_config={
            "skill_id": None,
            "covered": st.column_config.CheckboxColumn("Covered in Syllabus"),
            "skill_name": st.column_config.TextColumn("Skill Name"),
            "skill_category": st.column_config.TextColumn("Category"),
            "taxonomy_code": st.column_config.TextColumn("Taxonomy Code"),
        },
        key=editor_widget_key,
        alt="Syllabus skill coverage mapping table",
    )

    for _, row in edited_df.iterrows():
        draft_cov[int(row["skill_id"])] = bool(row["covered"])

    selected_ids = [sid for sid, is_cov in draft_cov.items() if is_cov]
    st.caption(
        f"Currently marked covered for **{prog_key or 'Unnamed Programme'}**: "
        f"**{len(selected_ids)}** of **{len(base_df)}** skills."
    )

    act1, act2, act3 = st.columns([2, 1, 1])
    with act1:
        if st.button("Save Syllabus Coverage to Database", type="primary", width="stretch", key="btn_save_syllabus_db"):
            if not prog_key:
                st.error("Please enter a valid Academic Programme Name before saving.")
            elif not selected_ids:
                st.warning(
                    "Please check at least one covered skill before saving so the programme syllabus is not empty."
                )
            else:
                res = save_programme_syllabus(prog_key, selected_ids, dsn=dsn)
                get_cached_filter_metadata.clear()
                invalidate_programme_editor_state(prog_key)
                st.session_state["syllabus_last_saved_programme"] = prog_key
                st.session_state["acad_pending_selected_programme"] = prog_key
                st.session_state["syllabus_input_feedback"] = (
                    f"Updated `{prog_key}` in `curriculum_skills` ({res['covered_count']} covered skills, reviewed {res['last_reviewed']})."
                )
                st.rerun()

    with act2:
        export_df = base_df.copy()
        export_df["covered"] = export_df["skill_id"].map(lambda sid: draft_cov.get(int(sid), False))
        export_df.insert(0, "programme_name", prog_key)
        st.download_button(
            "Export Syllabus CSV",
            data=export_df[["programme_name", "skill_name", "skill_category", "taxonomy_code", "covered"]]
            .to_csv(index=False)
            .encode("utf-8"),
            file_name=f"syllabus_{str(prog_key or 'programme').lower().replace(' ', '_')}.csv",
            mime="text/csv",
            width="stretch",
            key="btn_export_syllabus_csv",
        )

    with act3:
        if edit_mode == EDIT_MODE and prog_key in existing_names:
            if st.button("Delete Programme", width="stretch", key="btn_delete_programme"):
                delete_programme_syllabus(prog_key, dsn=dsn)
                get_cached_filter_metadata.clear()
                invalidate_programme_editor_state(prog_key)
                if st.session_state.get("syllabus_last_saved_programme") == prog_key:
                    st.session_state.pop("syllabus_last_saved_programme", None)
                if st.session_state.get("acad_selected_programme") == prog_key:
                    st.session_state["acad_pending_selected_programme"] = ""
                st.rerun()

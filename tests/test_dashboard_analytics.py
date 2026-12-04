from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from analytics.curriculum_syllabus import (
    delete_programme_syllabus,
    get_covered_skill_names,
    has_available_syllabus,
    parse_uploaded_syllabus_content,
    save_programme_syllabus,
)
from analytics.db import FilterCriteria, build_posting_filter_clause, load_db_dsn
import collect_data
import scraper.scrape_maukerja as scrape_maukerja
from analytics.gap_match.job_seeker_match import (
    WELL_MATCHED_THRESHOLD_PCT,
    compute_skill_match_condition,
)
from analytics.gap_match.syllabus_gap import classify_gap_priority, evaluate_syllabus_gap
from modules.layout_manager import (
    VIEW_WIDGET_CATALOG,
    WidgetDescriptor,
    auto_arrange_widgets,
    build_layout_rows,
    load_widget_module,
)
from analytics.queries.role_counts import fetch_role_required_skill_percentages
from streamlit.testing.v1 import AppTest


class FilterBuilderTests(unittest.TestCase):
    def test_default_filter_produces_clean_where_clause(self) -> None:
        where_sql, params = build_posting_filter_clause(FilterCriteria())
        self.assertEqual(where_sql, "WHERE 1=1")
        self.assertEqual(params, [])

    def test_parameterized_filters_cover_all_sidebar_fields(self) -> None:
        criteria = FilterCriteria(
            salary_min=4000.0,
            salary_max=12000.0,
            include_undisclosed_salary=False,
            role_categories=("Cloud & DevOps", "Cybersecurity"),
            states=("Kuala Lumpur", "Selangor"),
            cities=("Cyberjaya",),
            experience_levels=("Mid", "Senior"),
            employment_types=("Full-time",),
            companies=("Acme Tech",),
            required_skills=("Python", "AWS"),
            active_only=True,
        )
        where_sql, params = build_posting_filter_clause(criteria)
        self.assertIn("pf.is_active = TRUE", where_sql)
        self.assertIn("rc.role_category_name = ANY(%s)", where_sql)
        self.assertIn("l.state = ANY(%s)", where_sql)
        self.assertIn("l.city = ANY(%s)", where_sql)
        self.assertIn("pf.seniority_level = ANY(%s)", where_sql)
        self.assertIn("c.company_name = ANY(%s)", where_sql)
        self.assertIn("s_flt.skill_name = ANY(%s)", where_sql)
        self.assertEqual(params[0], 4000.0)
        self.assertEqual(params[1], 12000.0)
        self.assertEqual(len(params), 9)


class JobSeekerMatchConditionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.role_skills_df = pd.DataFrame(
            [
                {"skill_name": "Python", "skill_category": "Programming Language", "mention_count": 30, "required_pct": 75.0},
                {"skill_name": "SQL", "skill_category": "Programming Language", "mention_count": 26, "required_pct": 65.0},
                {"skill_name": "AWS", "skill_category": "Cloud", "mention_count": 20, "required_pct": 50.0},
                {"skill_name": "Docker", "skill_category": "Cloud", "mention_count": 16, "required_pct": 40.0},
                {"skill_name": "Kubernetes", "skill_category": "Cloud", "mention_count": 12, "required_pct": 30.0},
            ]
        )

    def test_eighty_percent_or_higher_triggers_well_matched(self) -> None:
        # 4 out of 5 skills = 80.0% -> Well Matched!
        res = compute_skill_match_condition(
            personal_skills=["Python", "SQL", "AWS", "Docker"],
            role_skills_df=self.role_skills_df,
            role_label="Cloud & DevOps",
        )
        self.assertEqual(res.match_percentage, WELL_MATCHED_THRESHOLD_PCT)
        self.assertTrue(res.is_well_matched)
        self.assertIn("Well Matched!", res.status_message)
        self.assertEqual(list(res.missing_skills_ranked["skill_name"]), ["Kubernetes"])

    def test_below_eighty_percent_ranks_missing_skills_by_frequency(self) -> None:
        # 1 out of 5 skills = 20.0% -> Needs upskilling, missing ranked strictly by mention_count DESC
        res = compute_skill_match_condition(
            personal_skills=["Docker"],
            role_skills_df=self.role_skills_df,
            role_label="Cloud & DevOps",
        )
        self.assertEqual(res.match_percentage, 20.0)
        self.assertFalse(res.is_well_matched)
        self.assertNotIn("Well Matched!", res.status_message)
        self.assertEqual(
            list(res.missing_skills_ranked["skill_name"]),
            ["Python", "SQL", "AWS", "Kubernetes"],
        )
        self.assertEqual(
            list(res.missing_skills_ranked["priority_rank"]),
            [1, 2, 3, 4],
        )
        self.assertEqual(
            list(res.missing_skills_ranked["projected_match_pct"]),
            [40.0, 60.0, 80.0, 100.0],
        )

    def test_empty_role_skills_handled_safely(self) -> None:
        empty_df = pd.DataFrame(columns=["skill_name", "skill_category", "mention_count", "required_pct"])
        res = compute_skill_match_condition(["Python"], empty_df, role_label="Empty Role")
        self.assertFalse(res.role_has_data)
        self.assertEqual(res.match_percentage, 0.0)
        self.assertFalse(res.is_well_matched)


class SyllabusGapSafeguardTests(unittest.TestCase):
    def test_empty_syllabus_prevents_logical_error_and_prompts_user(self) -> None:
        with patch("analytics.gap_match.syllabus_gap.list_programmes", return_value=[]):
            report = evaluate_syllabus_gap(programme_name=None)
        self.assertFalse(report.syllabus_available)
        self.assertIsNotNone(report.prompt_message)
        self.assertIn("upload", report.prompt_message.lower())
        self.assertTrue(report.indicator_table.empty)

    def test_zero_covered_skills_programme_prompts_selection_or_upload(self) -> None:
        with (
            patch(
                "analytics.gap_match.syllabus_gap.list_programmes",
                return_value=[{"programme_name": "BSc CS", "covered_count": 5}],
            ),
            patch("analytics.gap_match.syllabus_gap.has_available_syllabus", return_value=False),
        ):
            report = evaluate_syllabus_gap(programme_name="Empty Diploma")
        self.assertFalse(report.syllabus_available)
        self.assertEqual(report.available_programmes, ["BSc CS"])
        self.assertIn("empty", report.prompt_message.lower())

    def test_gap_priority_classification(self) -> None:
        self.assertEqual(classify_gap_priority(True, 30.0, "Surging"), "Covered in Syllabus")
        self.assertEqual(classify_gap_priority(False, 20.0, "Stable"), "Critical Gap")
        self.assertEqual(classify_gap_priority(False, 5.0, "Surging"), "High Gap")
        self.assertEqual(classify_gap_priority(False, 3.0, "Stable"), "Moderate Gap")


class LayoutAndDynamicLoadingTests(unittest.TestCase):
    def test_auto_arrange_pairs_half_width_widgets_together(self) -> None:
        items = [
            WidgetDescriptor("w_half_1", "widgets.a", "Half 1", default_span="half"),
            WidgetDescriptor("w_full_1", "widgets.b", "Full 1", default_span="full"),
            WidgetDescriptor("w_half_2", "widgets.c", "Half 2", default_span="half"),
        ]
        arranged = auto_arrange_widgets(items)
        rows = build_layout_rows(arranged)
        self.assertEqual(len(rows), 2)
        self.assertEqual([w.widget_id for w in rows[0]], ["w_half_1", "w_half_2"])
        self.assertEqual([w.widget_id for w in rows[1]], ["w_full_1"])

    def test_lazy_widget_loading_only_imports_requested_module(self) -> None:
        target = "widgets.academic_role_donut"
        unrelated = "widgets.jobseeker_geo_map"
        sys.modules.pop(target, None)
        sys.modules.pop(unrelated, None)

        mod = load_widget_module(target)
        self.assertTrue(hasattr(mod, "render"))
        self.assertIn(target, sys.modules)
        self.assertNotIn(unrelated, sys.modules)

    def test_shared_widgets_present_in_both_views(self) -> None:
        acad_ids = {w.widget_id for w in VIEW_WIDGET_CATALOG["academic_planner"]}
        js_ids = {w.widget_id for w in VIEW_WIDGET_CATALOG["job_seeker"]}
        self.assertIn("shared_skill_trends", acad_ids & js_ids)
        self.assertIn("shared_employer_trends", acad_ids & js_ids)


class CurriculumDatabaseIntegrationTests(unittest.TestCase):
    TEST_PROGRAMME = "__ci_test_bsc_software_engineering__"

    def tearDown(self) -> None:
        delete_programme_syllabus(self.TEST_PROGRAMME)

    def test_syllabus_upload_parse_save_and_gap_evaluation_roundtrip(self) -> None:
        payload = json.dumps(
            {
                "programme_name": self.TEST_PROGRAMME,
                "skills": ["Python", "SQL", "Git", "Agile / Scrum"],
            }
        ).encode("utf-8")
        parsed = parse_uploaded_syllabus_content("syllabus.json", payload)
        self.assertGreaterEqual(len(parsed["matched_skill_ids"]), 4)

        save_res = save_programme_syllabus(self.TEST_PROGRAMME, parsed["matched_skill_ids"])
        self.assertEqual(save_res["covered_count"], len(parsed["matched_skill_ids"]))
        self.assertTrue(has_available_syllabus(self.TEST_PROGRAMME))

        covered_names = get_covered_skill_names(self.TEST_PROGRAMME)
        self.assertTrue({"Python", "SQL", "Git"}.issubset(covered_names))

        gap_report = evaluate_syllabus_gap(self.TEST_PROGRAMME)
        self.assertTrue(gap_report.syllabus_available)
        self.assertFalse(gap_report.indicator_table.empty)
        self.assertGreater(len(gap_report.missing_market_skills) + len(gap_report.aligned_market_skills), 0)


class DashboardEndToEndUITests(unittest.TestCase):
    def test_first_launch_views_toggles_and_rearrangement(self) -> None:
        at = AppTest.from_file("dashboard.py", default_timeout=30)
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.button), 2)

        # Launch Academic Planner View & verify empty-syllabus safeguard when comparison toggled on
        at.button(key="btn_launch_academic").click().run()
        self.assertFalse(at.exception)
        at.toggle(key="acad_syllabus_compare_toggle").set_value(True).run()
        self.assertFalse(at.exception)
        self.assertTrue(any("Syllabus Skill List Required" in w.value for w in at.warning))

        # Rearrange top widget down one slot
        at.button(key="card_dn_academic_planner_academic_curriculum_gap").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(
            at.session_state["widget_layout_academic_planner"][1]["widget_id"],
            "academic_curriculum_gap",
        )

        # Switch to Job Seeker View and verify <80% vs >=80% skill-gap toggle behavior
        at.session_state["selected_view"] = "job_seeker"
        at.session_state["top_right_view_switcher"] = "job_seeker"
        at.run()
        self.assertFalse(at.exception)

        at.toggle(key="js_skill_gap_toggle").set_value(True).run()
        self.assertFalse(at.exception)
        self.assertTrue(any("Skill Match:" in w.value for w in at.warning))

        target_role = at.session_state["js_target_role"]
        top_df = fetch_role_required_skill_percentages(role_category=target_role, limit=10)
        top_skills = top_df["skill_name"].tolist()
        at.session_state["personal_skills"] = top_skills[: max(1, int(len(top_skills) * 0.9))]
        at.run()
        self.assertFalse(at.exception)
        self.assertTrue(any("Well Matched" in s.value for s in at.success))


class AcademicSyllabusInputUITests(unittest.TestCase):
    def _make_fake_store(self):
        skills = [
            {"skill_id": 1, "skill_name": "Python", "skill_category": "Programming Language", "taxonomy_code": "PRG-01"},
            {"skill_id": 2, "skill_name": "SQL", "skill_category": "Database", "taxonomy_code": "DB-01"},
            {"skill_id": 3, "skill_name": "Docker", "skill_category": "Cloud & DevOps", "taxonomy_code": "CLD-01"},
        ]
        saved: dict[str, set[int]] = {}

        def fake_list_programmes(dsn=None):
            return [
                {
                    "programme_name": prog,
                    "covered_count": len(ids),
                    "total_rows": len(skills),
                    "last_reviewed": "2026-12-04",
                }
                for prog, ids in sorted(saved.items())
            ]

        def fake_get_mapping(programme_name: str, dsn=None):
            covered = saved.get((programme_name or "").strip(), set())
            return [
                {
                    **sk,
                    "covered": sk["skill_id"] in covered,
                    "last_reviewed": "2026-12-04" if programme_name.strip() in saved else None,
                }
                for sk in skills
            ]

        def fake_save(programme_name: str, covered_skill_ids, *, review_date=None, dsn=None):
            prog = (programme_name or "").strip()
            saved[prog] = {int(sid) for sid in covered_skill_ids}
            return {
                "programme_name": prog,
                "covered_count": len(saved[prog]),
                "total_skills": len(skills),
                "last_reviewed": "2026-12-04",
            }

        def fake_delete(programme_name: str, dsn=None):
            return len(skills) if saved.pop((programme_name or "").strip(), None) is not None else 0

        def fake_parse(filename: str, raw_bytes: bytes, dsn=None):
            data = json.loads(raw_bytes.decode("utf-8"))
            wanted = {s.lower() for s in data.get("skills", [])}
            matched = [sk for sk in skills if sk["skill_name"].lower() in wanted]
            return {
                "suggested_programme": data.get("programme_name", "Uploaded Prog"),
                "matched_skill_ids": [sk["skill_id"] for sk in matched],
                "matched_skill_names": [sk["skill_name"] for sk in matched],
                "unmatched_items": [],
            }

        return skills, saved, fake_list_programmes, fake_get_mapping, fake_save, fake_delete, fake_parse

    def test_create_programme_via_upload_shows_mapped_skills_in_edit_mode(self) -> None:
        _, _, fake_list, fake_mapping, fake_save, fake_delete, fake_parse = self._make_fake_store()

        def script():
            from analytics.db import FilterCriteria
            from widgets.academic_syllabus_input import render

            render(FilterCriteria(), {}, dsn="unused")

        with (
            patch("widgets.academic_syllabus_input.ensure_taxonomy_skills_seeded"),
            patch("widgets.academic_syllabus_input.list_programmes", side_effect=fake_list),
            patch("widgets.academic_syllabus_input.get_programme_skill_mapping", side_effect=fake_mapping),
            patch("widgets.academic_syllabus_input.save_programme_syllabus", side_effect=fake_save),
            patch("widgets.academic_syllabus_input.delete_programme_syllabus", side_effect=fake_delete),
            patch("widgets.academic_syllabus_input.parse_uploaded_syllabus_content", side_effect=fake_parse),
            patch("widgets.academic_syllabus_input.get_cached_filter_metadata.clear"),
        ):
            at = AppTest.from_function(script, default_timeout=15).run()
            self.assertFalse(at.exception)

            # Typing the new programme name creates an initial all-False editor state for "upload test"
            at.text_input(key="syllabus_new_prog_name").set_value("upload test").run()
            self.assertFalse(at.exception)
            self.assertTrue(any("**0** of **3** skills" in c.value for c in at.caption))

            # Upload a syllabus file and save directly
            payload = json.dumps({"skills": ["Python", "SQL"]}).encode("utf-8")
            at.file_uploader(key="syllabus_input_file_uploader").upload("syllabus.json", payload).run()
            self.assertFalse(at.exception)

            at.button(key="btn_apply_uploaded_syllabus").click().run()
            self.assertFalse(at.exception)
            self.assertTrue(any("**2** of **3** skills" in c.value for c in at.caption))

            # Switch to Edit Existing Programme: mappings must show up immediately without manual rerun
            at.radio(key="syllabus_input_mode").set_value("Edit Existing Programme").run()
            self.assertFalse(at.exception)
            self.assertEqual(at.selectbox(key="syllabus_editor_programme_select").value, "upload test")
            self.assertTrue(
                any("Currently marked covered for **upload test**: **2** of **3** skills." in c.value for c in at.caption)
            )
            editor_df = at.data_editor[0].value
            covered_names = set(editor_df.loc[editor_df["covered"], "skill_name"])
            self.assertEqual(covered_names, {"Python", "SQL"})

    def test_create_programme_manually_with_whitespace_and_edit_toggle(self) -> None:
        _, _, fake_list, fake_mapping, fake_save, fake_delete, fake_parse = self._make_fake_store()

        def script():
            from analytics.db import FilterCriteria
            from widgets.academic_syllabus_input import render

            render(FilterCriteria(), {}, dsn="unused")

        with (
            patch("widgets.academic_syllabus_input.ensure_taxonomy_skills_seeded"),
            patch("widgets.academic_syllabus_input.list_programmes", side_effect=fake_list),
            patch("widgets.academic_syllabus_input.get_programme_skill_mapping", side_effect=fake_mapping),
            patch("widgets.academic_syllabus_input.save_programme_syllabus", side_effect=fake_save),
            patch("widgets.academic_syllabus_input.delete_programme_syllabus", side_effect=fake_delete),
            patch("widgets.academic_syllabus_input.parse_uploaded_syllabus_content", side_effect=fake_parse),
            patch("widgets.academic_syllabus_input.get_cached_filter_metadata.clear"),
        ):
            at = AppTest.from_function(script, default_timeout=15).run()
            at.text_input(key="syllabus_new_prog_name").set_value("  manual test  ").run()
            self.assertFalse(at.exception)

            editor_key = at.session_state["syllabus_active_editor_key"]
            # Check row 0 (Python), then immediately uncheck it, then check row 0 + row 2 (Docker)
            at.session_state[editor_key] = {"edited_rows": {0: {"covered": True}}, "added_rows": [], "deleted_rows": []}
            at.run()
            self.assertTrue(any("**1** of **3** skills" in c.value for c in at.caption))

            at.session_state[editor_key] = {"edited_rows": {}, "added_rows": [], "deleted_rows": []}
            at.run()
            self.assertTrue(any("**0** of **3** skills" in c.value for c in at.caption))

            at.session_state[editor_key] = {
                "edited_rows": {0: {"covered": True}, 2: {"covered": True}},
                "added_rows": [],
                "deleted_rows": [],
            }
            at.run()
            at.button(key="btn_save_syllabus_db").click().run()
            self.assertFalse(at.exception)

            at.radio(key="syllabus_input_mode").set_value("Edit Existing Programme").run()
            self.assertFalse(at.exception)
            self.assertEqual(at.selectbox(key="syllabus_editor_programme_select").value, "manual test")
            editor_df = at.data_editor[0].value
            covered_names = set(editor_df.loc[editor_df["covered"], "skill_name"])
            self.assertEqual(covered_names, {"Python", "Docker"})

    def test_save_programme_while_compare_mode_active_updates_selection_safely(self) -> None:
        _, saved, fake_list, fake_mapping, fake_save, fake_delete, fake_parse = self._make_fake_store()
        saved["Existing Prog"] = {1}

        def fake_eval_gap(programme_name, filters=None, top_market_limit=50, dsn=None):
            from analytics.gap_match.syllabus_gap import SyllabusGapReport

            return SyllabusGapReport(
                syllabus_available=True,
                programme_name=programme_name,
                available_programmes=list(saved.keys()),
                prompt_message=None,
                market_skill_coverage_pct=50.0,
                demand_weighted_coverage_pct=50.0,
                aligned_market_skills=["Python"],
                missing_market_skills=["SQL"],
                low_demand_syllabus_skills=[],
                indicator_table=pd.DataFrame(),
            )

        def script():
            from analytics.db import FilterCriteria
            from widgets import academic_curriculum_gap, academic_syllabus_input

            academic_curriculum_gap.render(FilterCriteria(), {}, dsn="unused")
            academic_syllabus_input.render(FilterCriteria(), {}, dsn="unused")

        with (
            patch("widgets.academic_curriculum_gap.list_programmes", side_effect=fake_list),
            patch("widgets.academic_curriculum_gap.evaluate_syllabus_gap", side_effect=fake_eval_gap),
            patch("widgets.academic_syllabus_input.ensure_taxonomy_skills_seeded"),
            patch("widgets.academic_syllabus_input.list_programmes", side_effect=fake_list),
            patch("widgets.academic_syllabus_input.get_programme_skill_mapping", side_effect=fake_mapping),
            patch("widgets.academic_syllabus_input.save_programme_syllabus", side_effect=fake_save),
            patch("widgets.academic_syllabus_input.delete_programme_syllabus", side_effect=fake_delete),
            patch("widgets.academic_syllabus_input.parse_uploaded_syllabus_content", side_effect=fake_parse),
            patch("widgets.academic_syllabus_input.get_cached_filter_metadata.clear"),
        ):
            at = AppTest.from_function(script, default_timeout=15).run()
            self.assertFalse(at.exception)

            at.toggle(key="acad_syllabus_compare_toggle").set_value(True).run()
            self.assertFalse(at.exception)
            self.assertEqual(at.selectbox(key="acad_selected_programme").value, "Existing Prog")

            at.text_input(key="syllabus_new_prog_name").set_value("upload test").run()
            payload = json.dumps({"skills": ["Python", "Docker"]}).encode("utf-8")
            at.file_uploader(key="syllabus_input_file_uploader").upload("syllabus.json", payload).run()
            at.button(key="btn_apply_uploaded_syllabus").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(at.selectbox(key="acad_selected_programme").value, "upload test")

            at.radio(key="syllabus_input_mode").set_value("Edit Existing Programme").run()
            self.assertFalse(at.exception)
            self.assertEqual(at.selectbox(key="syllabus_editor_programme_select").value, "upload test")
            editor_df = at.data_editor[0].value
            self.assertEqual(set(editor_df.loc[editor_df["covered"], "skill_name"]), {"Python", "Docker"})


class ConfigAndCollectDataTests(unittest.TestCase):
    def test_load_db_dsn_reads_ini_with_percent_characters_and_validates_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            ini_path = Path(tmp_dir) / "test_config.ini"
            ini_path.write_text(
                "[postgresql]\n"
                "host = db.internal\n"
                "port = 5433\n"
                "dbname = ict_db\n"
                "user = collector\n"
                "password = sec%ret100%\n",
                encoding="utf-8",
            )
            dsn = load_db_dsn(ini_path)
            self.assertIn("host=db.internal", dsn)
            self.assertIn("port=5433", dsn)
            self.assertIn("dbname=ict_db", dsn)
            self.assertIn("user=collector", dsn)
            self.assertIn("sec%ret100%", dsn)

            empty_ini = Path(tmp_dir) / "missing_pg.ini"
            empty_ini.write_text("[scraper]\nheadless = true\n", encoding="utf-8")
            with self.assertRaises(KeyError):
                load_db_dsn(empty_ini)

    def test_collect_data_runs_scrapers_in_parallel_and_inserts_in_single_query(self) -> None:
        executed_queries: list[tuple[str, tuple]] = []

        class RecordingCursor:
            def __init__(self) -> None:
                self.rowcount = 0
                self._rows: list[tuple[str, str]] = []

            def __enter__(self) -> RecordingCursor:
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple = ()) -> None:
                executed_queries.append((sql, params))
                if "SELECT source, source_posting_id" in sql:
                    self._rows = [
                        ("jobstreet", "existing-js-1"),
                        ("maukerja", "existing-mk-1"),
                    ]
                elif "INSERT INTO raw_postings" in sql:
                    self.rowcount = len(params[0])

            def fetchall(self) -> list[tuple[str, str]]:
                return self._rows

        class RecordingConn:
            def __enter__(self) -> RecordingConn:
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def cursor(self) -> RecordingCursor:
                return RecordingCursor()

            def commit(self) -> None:
                pass

        js_entered = asyncio.Event()
        li_entered = asyncio.Event()
        mk_entered = asyncio.Event()

        async def fake_jobstreet(existing_posting_ids=None, **kwargs):
            self.assertIn("existing-js-1", existing_posting_ids)
            js_entered.set()
            await asyncio.wait_for(li_entered.wait(), timeout=2.0)
            await asyncio.wait_for(mk_entered.wait(), timeout=2.0)
            return [
                {
                    "source": "jobstreet",
                    "source_posting_id": "js-101",
                    "url": "https://my.jobstreet.com/job/101",
                    "raw_json": {"title": "Cloud Engineer"},
                },
                {
                    "source": "jobstreet",
                    "source_posting_id": "js-101",
                    "url": "https://my.jobstreet.com/job/101",
                    "raw_json": {"title": "Cloud Engineer duplicate"},
                },
            ]

        async def fake_linkedin(existing_posting_ids=None, **kwargs):
            li_entered.set()
            await asyncio.wait_for(js_entered.wait(), timeout=2.0)
            await asyncio.wait_for(mk_entered.wait(), timeout=2.0)
            return [
                {
                    "source": "linkedin",
                    "source_posting_id": "li-202",
                    "url": "https://my.linkedin.com/jobs/view/202",
                    "raw_json": {"title": "Data Analyst"},
                }
            ]

        async def fake_maukerja(existing_posting_ids=None, **kwargs):
            self.assertIn("existing-mk-1", existing_posting_ids)
            mk_entered.set()
            await asyncio.wait_for(js_entered.wait(), timeout=2.0)
            await asyncio.wait_for(li_entered.wait(), timeout=2.0)
            return [
                {
                    "source": "maukerja",
                    "source_posting_id": "cPP5rMOSgp",
                    "url": "https://www.maukerja.my/en/job/cPP5rMOSgp-it-engineer-iot",
                    "raw_json": {"title": "IT Engineer (IOT)"},
                }
            ]

        with (
            patch("collect_data.psycopg.connect", side_effect=lambda dsn: RecordingConn()),
            patch("collect_data.scrape_jobstreet_jobs", side_effect=fake_jobstreet),
            patch("collect_data.scrape_linkedin_jobs", side_effect=fake_linkedin),
            patch("collect_data.scrape_maukerja_jobs", side_effect=fake_maukerja),
        ):
            summary = collect_data.collect_data()

        self.assertEqual(summary, {"collected": 4, "unique": 3, "inserted": 3})
        insert_calls = [q for q in executed_queries if "INSERT INTO raw_postings" in q[0]]
        self.assertEqual(len(insert_calls), 1)
        _, bound_params = insert_calls[0]
        self.assertEqual(bound_params[0], ["jobstreet", "linkedin", "maukerja"])
        self.assertEqual(bound_params[1], ["js-101", "li-202", "cPP5rMOSgp"])

    def test_collect_data_still_inserts_when_one_scraper_fails(self) -> None:
        insert_calls: list[tuple] = []

        class RecordingCursor:
            rowcount = 1

            def __enter__(self) -> RecordingCursor:
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple = ()) -> None:
                if "INSERT INTO raw_postings" in sql:
                    insert_calls.append(params)

            def fetchall(self) -> list:
                return []

        class RecordingConn:
            def __enter__(self) -> RecordingConn:
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def cursor(self) -> RecordingCursor:
                return RecordingCursor()

            def commit(self) -> None:
                pass

        async def failing_linkedin(**kwargs):
            raise RuntimeError("HTTP 999 rate limit")

        async def ok_jobstreet(**kwargs):
            return [
                {
                    "source": "jobstreet",
                    "source_posting_id": "js-303",
                    "url": "https://my.jobstreet.com/job/303",
                    "raw_json": {"title": "Security Analyst"},
                }
            ]

        async def ok_maukerja(**kwargs):
            return [
                {
                    "source": "maukerja",
                    "source_posting_id": "mk-404",
                    "url": "https://www.maukerja.my/en/job/mk404-devops-engineer",
                    "raw_json": {"title": "DevOps Engineer"},
                }
            ]

        with (
            patch("collect_data.psycopg.connect", side_effect=lambda dsn: RecordingConn()),
            patch("collect_data.scrape_jobstreet_jobs", side_effect=ok_jobstreet),
            patch("collect_data.scrape_linkedin_jobs", side_effect=failing_linkedin),
            patch("collect_data.scrape_maukerja_jobs", side_effect=ok_maukerja),
        ):
            summary = collect_data.collect_data()

        self.assertEqual(summary["unique"], 2)
        self.assertEqual(len(insert_calls), 1)
        self.assertEqual(insert_calls[0][1], ["js-303", "mk-404"])

    def test_maukerja_helpers_parse_ids_urls_salaries_and_user_agent(self) -> None:
        self.assertEqual(
            scrape_maukerja.extract_posting_id(
                "website_search-cPP5rMOSgp",
                "https://www.maukerja.my/en/job/cPP5rMOSgp-it-engineer-iot",
            ),
            "cPP5rMOSgp",
        )
        self.assertEqual(
            scrape_maukerja.extract_posting_id(
                None,
                "https://www.maukerja.my/en/job/4669R1qQGl-graphic-designer-ict?utm_source=x",
            ),
            "4669R1qQGl",
        )
        self.assertEqual(
            scrape_maukerja.clean_url("/job/cPP5rMOSgp-it-engineer-iot?ref=search"),
            "https://www.maukerja.my/en/job/cPP5rMOSgp-it-engineer-iot",
        )
        self.assertEqual(
            scrape_maukerja.build_search_page_url(1),
            "https://www.maukerja.my/en/jobsearch/ict-jobs-in-malaysia",
        )
        self.assertEqual(
            scrape_maukerja.build_search_page_url(2),
            "https://www.maukerja.my/en/jobsearch/ict-jobs-in-malaysia?page=2",
        )
        self.assertEqual(
            scrape_maukerja.normalize_salary_label("RM2,500.00 - RM3,800.00 Per Month"),
            "RM2,500 - RM3,800 Per Month",
        )
        self.assertIsNone(scrape_maukerja.normalize_salary_label("Undisclosed"))
        self.assertEqual(
            scrape_maukerja.epoch_ms_to_iso_utc(1795968000000),
            "2026-11-29T16:00:00Z",
        )
        self.assertEqual(
            scrape_maukerja.align_user_agent_with_browser(
                "Mozilla/5.0 Chrome/124.0.0.0 Safari/537.36",
                "159.0.8154.6",
            ),
            "Mozilla/5.0 Chrome/159.0.8154.6 Safari/537.36",
        )


if __name__ == "__main__":
    unittest.main()

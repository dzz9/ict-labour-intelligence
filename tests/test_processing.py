from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

_SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from processing import pipeline as process_raw
from processing.pipeline import (
    AnalyticsLoader,
    extract_company_name,
    is_ict_related_job_title,
    map_role_category,
    normalize_company_name,
    normalize_job_title,
    normalize_location,
    process_raw_postings,
)
from processing.active_status import determine_is_active
from processing.analytics_loader import AnalyticsLoader as SplitAnalyticsLoader
from processing.clean_text import build_clean_document_text, strip_html
from processing.company import (
    extract_company_name as split_extract_company_name,
    normalize_company_name as split_normalize_company_name,
)
from processing.employment_type import normalize_employment_type
from processing.job_title import (
    is_ict_related_job_title as split_is_ict_related_job_title,
    normalize_job_title as split_normalize_job_title,
)
from processing.location import normalize_location as split_normalize_location
from processing.posted_date import parse_posted_date
from processing.role_category import ROLE_CATEGORY_RULES, map_role_category as split_map_role_category
from processing.salary import extract_salary_range
from processing.schema import ensure_companies_schema
from processing.seniority import normalize_seniority_level
from processing.skill_extractor import ExtractedSkill, SkillExtractor
from processing.whitespace import normalize_whitespace


class NormalizeJobTitleTests(unittest.TestCase):
    def test_removes_salary_ranges_and_caps(self) -> None:
        cases = [
            ("Regional IT Director (up to RM 50K)", "Regional IT Director"),
            ("Technical Support Engineer (JB) | Up to RM5000", "Technical Support Engineer"),
            ("Software Engineer (RM 5,000 - RM 8,000/month)", "Software Engineer"),
            ("Java Developer - RM6k-9k + Bonus", "Java Developer"),
            ("IT Support (Basic RM3500 + Allowance)", "IT Support"),
            ("Data Engineer | MYR 8,000 - 12,000", "Data Engineer"),
            ("Cloud Architect (Up to 15k MYR)", "Cloud Architect"),
            ("DevOps Engineer (Salary: $5,000 - $8,000/mth)", "DevOps Engineer"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), expected)

    def test_removes_locations_and_based_clauses(self) -> None:
        cases = [
            ("IT Director - Asia", "IT Director"),
            ("Head of IT, Malaysia", "Head of IT"),
            ("IT Service Desk Specialist - Malaysia", "IT Service Desk Specialist"),
            ("Data Center IT Operations Manager-Malaysia", "Data Center IT Operations Manager"),
            ("Data Centre IT Engineer (Based JB)", "Data Centre IT Engineer"),
            ("SVP, Group IT – based in Kuala Lumpur, Malaysia", "SVP, Group IT"),
            ("Field Technician (Johor dan Melaka)", "Field Technician"),
            ("(Ipoh/Malaysia)IT Engineer [資訊工程師]", "IT Engineer"),
            (
                "IT Engineer (New start-up manufacturing in Senai, Johor)",
                "IT Engineer (New start-up manufacturing)",
            ),
            ("KL-based Software Engineer", "Software Engineer"),
            ("Network Engineer @ Cyberjaya", "Network Engineer"),
            ("Kuala Lumpur / Penang - Senior Cloud Engineer", "Senior Cloud Engineer"),
            ("Software Engineer - Remote (Malaysia)", "Software Engineer"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), expected)

    def test_removes_perks_and_recruiting_fluff(self) -> None:
        cases = [
            (
                "Data Center Asset Management (Fresh Grads Welcome | Training Provided)",
                "Data Center Asset Management",
            ),
            (
                "Data Center Fresh Graduate Program (Training Provided)",
                "Data Center Fresh Graduate Program",
            ),
            (
                "Fresh Graduate Data Center Training Provided | Engineer (Facilities/IT/Asset)",
                "Fresh Graduate Data Center | Engineer (Facilities/IT/Asset)",
            ),
            (
                "IT Operations Technician(Data center/ Fresh Grads welcomed)",
                "IT Operations Technician (Data center)",
            ),
            (
                "IT Support Engineer (Urgent Hiring | 5 Days Work | Near MRT | Parking Provided)",
                "IT Support Engineer",
            ),
            (
                "System Administrator - Attractive Salary + Shift Allowance",
                "System Administrator",
            ),
            ("IT & System Support 运维&系统支援", "IT & System Support"),
            ("11 - Senior Manager, IT Solutions (SAP)", "Senior Manager, IT Solutions (SAP)"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), expected)

    def test_preserves_meaningful_terms_and_avoids_false_positives(self) -> None:
        unchanged = [
            "Sr. Director, Manufacturing IT and Asia IT Operations",
            "Huawei APAC Wireless Solution Sales Product Engineer",
            "Cloud-based Systems Engineer",
            "Remote Support Engineer",
            "Data Centre IT Engineer (Fresh Grad/Senior)",
            "IT / MIS Officer or Executive (ERP Application Support / Hardware Infra Support)",
            "Software Engineer(s)",
            "Network Support Analyst-3",
            "M365 Business Analyst",
        ]
        for raw in unchanged:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), raw)

    def test_normalizes_all_caps_and_fallbacks(self) -> None:
        self.assertEqual(normalize_job_title("IT MANAGER"), "IT Manager")
        self.assertEqual(
            normalize_job_title("HEAD, BUSINESS SOLUTIONS & IT"),
            "Head, Business Solutions & IT",
        )
        self.assertEqual(
            normalize_job_title("ICT OFFICER / EXECUTIVE"),
            "ICT Officer / Executive",
        )
        self.assertEqual(normalize_job_title("Malaysia"), "Malaysia")
        self.assertEqual(normalize_job_title("   "), "")
        self.assertEqual(normalize_job_title(None), "")

    def test_role_category_preserved_after_normalization(self) -> None:
        raw = "Technical Support Engineer (JB) | Up to RM5000"
        cleaned = normalize_job_title(raw)
        self.assertEqual(
            map_role_category(cleaned, {}),
            map_role_category(raw, {}),
        )

    def test_removes_company_and_branch_names_matching_company_field(self) -> None:
        cases = [
            (
                "Technical Assistant (McDonald\u2019s Kuching 1)",
                "McDonald's Malaysia (Gerbang Alaf Restaurants Sdn Bhd)",
                "Technical Assistant",
            ),
            (
                "Technical Assistant (McDonald\u2019s Pandu Lalu Seremban 1 (Berhampiran Muzium))",
                "McDonald's Malaysia (Gerbang Alaf Restaurants Sdn Bhd)",
                "Technical Assistant",
            ),
            (
                "IT Manager (Chiang Heng HQ Perai)",
                "Chiang Heng Gold and Diamond Sdn Bhd",
                "IT Manager",
            ),
            (
                "Project Coordinator (Chiang Heng Sinar Puchong Hub)",
                "Chiang Heng Gold and Diamond Sdn Bhd",
                "Project Coordinator",
            ),
            (
                "Service Crew (KyoChon ICT Central)",
                "KyoChon Sdn Bhd",
                "Service Crew",
            ),
            (
                "IT Manager - The Nautilus, Curio Collection by Hilton",
                "Hilton",
                "IT Manager",
            ),
            (
                "Manager, IT Operations (Proton Capital)",
                "Proton",
                "Manager, IT Operations",
            ),
            (
                "Software Engineer (Backend, Grab KL)",
                "Grab Holdings",
                "Software Engineer (Backend)",
            ),
            (
                "IT Support (Agrobank Shah Alam)",
                "Bank Pertanian Malaysia Berhad (Agrobank)",
                "IT Support",
            ),
            (
                "IT Executive - Blue Solutions KL",
                "Blue Solutions Sdn Bhd",
                "IT Executive",
            ),
            (
                "Chiang Heng Perai - IT Manager",
                "Chiang Heng Gold and Diamond Sdn Bhd",
                "IT Manager",
            ),
            (
                "Software Engineer (Data Center / Chiang Heng Perai)",
                "Chiang Heng Gold and Diamond Sdn Bhd",
                "Software Engineer (Data Center)",
            ),
        ]
        for raw, company, expected in cases:
            with self.subTest(raw=raw, company=company):
                self.assertEqual(normalize_job_title(raw, company=company), expected)

    def test_preserves_titles_against_company_false_positives(self) -> None:
        cases = [
            (
                "Huawei APAC Wireless Solution Sales Product Engineer",
                "Huawei Technologies (Malaysia) Sdn. Bhd",
                "Huawei APAC Wireless Solution Sales Product Engineer",
            ),
            (
                "Cloud Engineer (AWS)",
                "Amazon Web Services (AWS)",
                "Cloud Engineer (AWS)",
            ),
            (
                "Senior Manager, IT Solutions (SAP)",
                "SAP Malaysia Sdn Bhd",
                "Senior Manager, IT Solutions (SAP)",
            ),
            (
                "Senior IT Manager (Education)",
                "Raffles Education Limited",
                "Senior IT Manager (Education)",
            ),
            (
                "IT Engineer (Services)",
                "Tech Mahindra ICT Services Sdn Bhd",
                "IT Engineer (Services)",
            ),
            (
                "Software Engineer (Confidential Project)",
                "Confidential Company",
                "Software Engineer (Confidential Project)",
            ),
            (
                "IT Support (Private Cloud)",
                "Private Advertiser",
                "IT Support (Private Cloud)",
            ),
            (
                "Senior IT Executive (System & Network Analyst)",
                "Transaction Network Services (TNS)",
                "Senior IT Executive (System & Network Analyst)",
            ),
        ]
        for raw, company, expected in cases:
            with self.subTest(raw=raw, company=company):
                self.assertEqual(normalize_job_title(raw, company=company), expected)

    def test_removes_language_and_candidate_requirements(self) -> None:
        cases = [
            ("Project Manager - Mandarin Speaker", "Project Manager"),
            ("Procurement Specialist (Mandarin Speaker)", "Procurement Specialist"),
            ("IT Support Executive - Mandarin Speaker", "IT Support Executive"),
            ("Recruitment Coordinator - Mandarin/Cantonese", "Recruitment Coordinator"),
            ("IT Engineer (Japanese Speaker) - Entry level", "IT Engineer - Entry level"),
            (
                "L1 Helpdesk Analyst | MRT Bandar Utama | Korean speaker (TOPIK 4 and above)",
                "L1 Helpdesk Analyst | MRT Bandar Utama",
            ),
            ("Software Engineer (Mandarin)", "Software Engineer"),
            ("Project Manager - Mandarin", "Project Manager"),
            ("Mandarin-Speaking Software Engineer", "Software Engineer"),
            ("Mandarin Speaking Project Manager", "Project Manager"),
            ("Customer Support (Fluent in Mandarin & English)", "Customer Support"),
            ("IT Support (BM & Mandarin)", "IT Support"),
            ("Software Engineer (Java / Mandarin Speaker)", "Software Engineer (Java)"),
            ("Helpdesk Analyst (JLPT N2 & above)", "Helpdesk Analyst"),
            (
                "IT Engineer (Min 3 Years Experience | Own Transport | Malaysians Only)",
                "IT Engineer",
            ),
            ("Field Technician (SPM / STPM | Valid Driving License)", "Field Technician"),
            ("Support Executive (Willing to Travel | Female Preferred)", "Support Executive"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), expected)

    def test_preserves_language_subject_roles_and_non_requirements(self) -> None:
        unchanged = [
            "English/Mandarin/ICT/Science Teacher",
            "Teacher - Mandarin/English/Maths/ICT/Physics/Chemistry/Biology/PE/Supervision",
            "Mandarin Teacher",
            "Japanese Translator",
            "Translator (Mandarin / English)",
            "IT Business Analyst for Cloud (License Management)",
            "Data Centre Shift NOC Engineer (BMS)",
            "IT Support (BI)",
        ]
        for raw in unchanged:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_job_title(raw), raw)

    def test_maukerja_sample_payloads_title_normalization(self) -> None:
        sample_dir = Path(__file__).resolve().parent / "fixtures"
        mandarin_sample = json.loads(
            (sample_dir / "sample-maukerja-ICCGwgQXcP.json").read_text(encoding="utf-8")
        )
        mcd_sample = json.loads(
            (sample_dir / "sample-maukerja-244X5qhzNo.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            normalize_job_title(
                mandarin_sample["title"],
                company=extract_company_name(mandarin_sample),
            ),
            "Project Manager",
        )
        self.assertEqual(
            normalize_job_title(
                mcd_sample["title"],
                company=extract_company_name(mcd_sample),
            ),
            "Technical Assistant",
        )

    def test_backfill_normalized_job_titles_uses_company_field(self) -> None:
        recorded_updates: list[tuple[str, int]] = []

        class BackfillCursor:
            def __enter__(self) -> "BackfillCursor":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple[object, ...] = ()) -> None:
                pass

            def fetchall(self) -> list[tuple[object, ...]]:
                return [
                    (
                        1,
                        "Technical Assistant (McDonald\u2019s Kuching 1)",
                        {
                            "title": "Technical Assistant (McDonald\u2019s Kuching 1)",
                            "company": "McDonald's Malaysia (Gerbang Alaf Restaurants Sdn Bhd)",
                        },
                    ),
                    (
                        2,
                        "Project Manager - Mandarin Speaker",
                        {
                            "title": "Project Manager - Mandarin Speaker",
                            "company": "Tech Mahindra ICT Services Sdn Bhd",
                        },
                    ),
                ]

            def executemany(self, sql: str, seq: list[tuple[str, int]]) -> None:
                recorded_updates.extend(seq)

        class BackfillConn:
            def __enter__(self) -> "BackfillConn":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def cursor(self) -> BackfillCursor:
                return BackfillCursor()

            def commit(self) -> None:
                pass

        with patch("processing.pipeline.psycopg.connect", return_value=BackfillConn()):
            stats = process_raw.backfill_normalized_job_titles("dbname=mock")

        self.assertEqual(stats, {"checked": 2, "updated": 2})
        self.assertEqual(
            recorded_updates,
            [
                ("Technical Assistant", 1),
                ("Project Manager", 2),
            ],
        )


class NormalizeLocationTests(unittest.TestCase):
    def test_linkedin_criteria_location_and_fallback(self) -> None:
        cases = [
            (
                {"criteria": {"location": "Petaling Jaya, Selangor, Malaysia"}},
                ("Petaling Jaya", "Selangor"),
            ),
            (
                {"criteria": {"location": "Kuala Lumpur, Federal Territory of Kuala Lumpur, Malaysia"}},
                ("Kuala Lumpur", "Kuala Lumpur"),
            ),
            (
                {"criteria": {"location": "WP. Kuala Lumpur, Federal Territory of Kuala Lumpur, Malaysia"}},
                ("Kuala Lumpur", "Kuala Lumpur"),
            ),
            (
                {"criteria": {"location": "Taman Wilayah, Federal Territory of Kuala Lumpur, Malaysia"}},
                ("Taman Wilayah", "Kuala Lumpur"),
            ),
            (
                {"criteria": {"location": "Putrajaya, Putrajaya Federal Territory, Malaysia"}},
                ("Putrajaya", "Putrajaya"),
            ),
            (
                {"criteria": {"location": "Ayer Keroh, Malacca, Malaysia"}},
                ("Ayer Keroh", "Melaka"),
            ),
            (
                {"criteria": {"location": "Johor Baharu, Johore, Malaysia"}},
                ("Johor Bahru", "Johor"),
            ),
            (
                {"criteria": {"location": "Greater Kuala Lumpur"}},
                ("Kuala Lumpur", "Kuala Lumpur"),
            ),
            (
                {"criteria": {"location": "Greater Johor Bahru"}},
                ("Johor Bahru", "Johor"),
            ),
            (
                {"criteria": {"location": "Penang, Malaysia"}},
                ("Unknown", "Penang"),
            ),
            (
                {
                    "criteria": {"Employment type": "Full-time"},
                    "location": "Bayan Lepas, Penang, Malaysia (Hybrid)",
                },
                ("Bayan Lepas", "Penang"),
            ),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload):
                self.assertEqual(normalize_location(payload), expected)

    def test_jobstreet_gfj_location_suburb_and_state(self) -> None:
        cases = [
            (
                {"gfj_location": {"suburb": "Cyberjaya", "state": "Selangor"}},
                ("Cyberjaya", "Selangor"),
            ),
            (
                {"gfj_location": {"suburb": "Bangsar South", "state": "Kuala Lumpur"}},
                ("Bangsar South", "Kuala Lumpur"),
            ),
            (
                {"gfj_location": {"suburb": "Kelana Jaya", "state": "Selangor"}},
                ("Kelana Jaya", "Selangor"),
            ),
            (
                {"gfj_location": {"suburb": "Kuching", "state": "Sarawak"}},
                ("Kuching", "Sarawak"),
            ),
            (
                {"gfj_location": {"suburb": "Kuantan", "state": "Pahang"}},
                ("Kuantan", "Pahang"),
            ),
            (
                {"gfj_location": {"suburb": None, "state": "Kuala Lumpur"}, "location": "Kuala Lumpur"},
                ("Kuala Lumpur", "Kuala Lumpur"),
            ),
            (
                {"gfj_location": {"suburb": None, "state": "Johor"}, "location": "Johor"},
                ("Unknown", "Johor"),
            ),
            (
                {
                    "gfj_location": {"suburb": None, "state": "Penang"},
                    "location": "Seberang Perai, Penang",
                },
                ("Seberang Perai", "Penang"),
            ),
            (
                {
                    "gfj_location": {"suburb": None, "state": "Johor"},
                    "location": "Johor Bahru District, Johor",
                },
                ("Johor Bahru", "Johor"),
            ),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload):
                self.assertEqual(normalize_location(payload), expected)

    def test_avoids_region_groups_and_handles_fallbacks(self) -> None:
        region_groups = {"Klang Valley", "Northern", "Southern", "East Coast", "East Malaysia"}
        sample_payloads = [
            {"gfj_location": {"suburb": "Petaling Jaya", "state": "Selangor"}},
            {"gfj_location": {"suburb": "George Town", "state": "Penang"}},
            {"gfj_location": {"suburb": "Johor Bahru", "state": "Johor"}},
            {"gfj_location": {"suburb": "Kota Kinabalu", "state": "Sabah"}},
            {"criteria": {"location": "Klang Valley, Selangor"}},
            {"criteria": {"location": "Klang Valley"}},
        ]
        for payload in sample_payloads:
            city, state = normalize_location(payload)
            self.assertNotIn(city, region_groups)
            self.assertNotIn(state, region_groups)

        self.assertEqual(
            normalize_location({"criteria": {"location": "Klang Valley, Selangor"}}),
            ("Unknown", "Selangor"),
        )
        self.assertEqual(
            normalize_location({"location": "Malaysia", "work_arrangements": ["Remote"]}),
            ("Remote", "Remote"),
        )
        self.assertEqual(normalize_location({}), ("Unknown", "Unknown"))


class ExtractCompanyNameTests(unittest.TestCase):
    def test_extracts_from_structured_fields_and_fallbacks(self) -> None:
        self.assertEqual(extract_company_name({"company": "Le Creuset"}), "Le Creuset")
        self.assertEqual(
            extract_company_name({"company": "  ", "advertiser": {"name": "Celestica"}}),
            "Celestica",
        )
        self.assertEqual(
            extract_company_name(
                {
                    "company": "\ufffd",
                    "raw_html": '<a class="topcard__org-name-link" href="#">Le Creuset</a>',
                }
            ),
            "Le Creuset",
        )
        self.assertEqual(
            extract_company_name(
                {
                    "raw_html": '<span data-automation="advertiser-name">AirAsia</span>',
                }
            ),
            "AirAsia",
        )
        self.assertEqual(extract_company_name({}), "Unknown")

    def test_cleans_encoding_spacing_and_length_limits(self) -> None:
        self.assertEqual(
            normalize_company_name("The Coffee Bean &amp; Tea Leaf\ufffd®"),
            "The Coffee Bean & Tea Leaf",
        )
        self.assertEqual(
            normalize_company_name("Tech Mahindra ICT Services ( Malaysia ) SDN.BHD."),
            "Tech Mahindra ICT Services (Malaysia) SDN. BHD.",
        )
        self.assertEqual(
            normalize_company_name("B. Braun Medical Industries Sdn. Bhd."),
            "B. Braun Medical Industries Sdn. Bhd.",
        )
        self.assertEqual(len(normalize_company_name("A" * 250)), 200)

    def test_loader_deduplicates_companies_and_associates_company_id(self) -> None:
        companies_store: list[tuple[int, str]] = []
        inserted_facts: list[tuple[object, ...]] = []

        class FakeCursor:
            def __init__(self) -> None:
                self._result: tuple[object, ...] | None = None

            def __enter__(self) -> "FakeCursor":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple[object, ...] = ()) -> None:
                if "SELECT company_id" in sql:
                    target = str(params[0]).lower()
                    match = next((cid for cid, cname in companies_store if cname.lower() == target), None)
                    self._result = (match,) if match is not None else None
                elif "INSERT INTO companies" in sql:
                    cid = len(companies_store) + 1
                    companies_store.append((cid, str(params[0])))
                    self._result = (cid,)
                elif "INSERT INTO postings_fact" in sql:
                    inserted_facts.append(params)
                    self._result = (len(inserted_facts),)

            def fetchone(self) -> tuple[object, ...] | None:
                return self._result

        class FakeConn:
            def cursor(self) -> FakeCursor:
                return FakeCursor()

        loader = AnalyticsLoader(FakeConn())  # type: ignore[arg-type]
        cid1 = loader.get_or_create_company("Celestica")
        cid2 = loader.get_or_create_company("CELESTICA")
        self.assertEqual(cid1, cid2)
        self.assertEqual(companies_store, [(1, "Celestica")])

        posting_id = loader.insert_posting_fact(
            raw_posting_id=10,
            company_id=cid1,
            role_category_id=2,
            location_id=3,
            job_title="Software Engineer",
            seniority_level="Mid",
            employment_type="Full-time",
            salary_min=None,
            salary_max=None,
            posted_date=date(2026, 11, 24),
            collected_date=date(2026, 11, 24),
            is_active=True,
        )
        self.assertEqual(posting_id, 1)
        self.assertEqual(inserted_facts[0][0:4], (10, cid1, 2, 3))

    def test_sample_linkedin_payload_and_process_raw_postings_pipeline(self) -> None:
        sample_path = Path(__file__).resolve().parent / "fixtures" / "sample-linkedin-4468715033.json"
        sample_payload = json.loads(sample_path.read_text(encoding="utf-8"))
        self.assertEqual(extract_company_name(sample_payload), "Le Creuset")

        html_only_payload = {k: v for k, v in sample_payload.items() if k != "company"}
        self.assertEqual(extract_company_name(html_only_payload), "Le Creuset")

        companies_rows: list[tuple[int, str]] = []
        fact_rows: list[tuple[object, ...]] = []

        class PipelineCursor:
            def __init__(self) -> None:
                self._one: tuple[object, ...] | None = None
                self._all: list[tuple[object, ...]] = []

            def __enter__(self) -> "PipelineCursor":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple[object, ...] = ()) -> None:
                if "to_regclass('public.companies')" in sql:
                    self._one = ("companies",)
                elif "information_schema.columns" in sql:
                    self._one = (1,)
                elif "FROM raw_postings" in sql and "WHERE COALESCE(processed" in sql:
                    self._all = [
                        (
                            1,
                            "linkedin",
                            "4468715033",
                            sample_payload["url"],
                            datetime(2026, 11, 24, tzinfo=timezone.utc),
                            sample_payload,
                        )
                    ]
                elif "FROM postings_fact pf" in sql:
                    self._all = []
                elif "SELECT company_id" in sql:
                    target = str(params[0]).lower()
                    cid = next((i for i, n in companies_rows if n.lower() == target), None)
                    self._one = (cid,) if cid is not None else None
                elif "INSERT INTO companies" in sql:
                    cid = len(companies_rows) + 1
                    companies_rows.append((cid, str(params[0])))
                    self._one = (cid,)
                elif "SELECT location_id" in sql or "SELECT role_category_id" in sql or "SELECT skill_id" in sql:
                    self._one = None
                elif "INSERT INTO locations" in sql or "INSERT INTO role_categories" in sql or "INSERT INTO skills" in sql:
                    self._one = (1,)
                elif "INSERT INTO postings_fact" in sql:
                    fact_rows.append(params)
                    self._one = (101,)

            def executemany(self, sql: str, seq: object) -> None:
                pass

            def fetchone(self) -> tuple[object, ...] | None:
                return self._one

            def fetchall(self) -> list[tuple[object, ...]]:
                return self._all

        class PipelineConn:
            def __enter__(self) -> "PipelineConn":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def cursor(self) -> PipelineCursor:
                return PipelineCursor()

            def commit(self) -> None:
                pass

            def rollback(self) -> None:
                pass

        with patch("processing.pipeline.psycopg.connect", return_value=PipelineConn()):
            stats = process_raw_postings("dbname=mock")

        self.assertEqual(stats["loaded"], 1)
        self.assertEqual(stats["failed"], 0)
        self.assertEqual(companies_rows, [(1, "Le Creuset")])
        self.assertEqual(fact_rows[0][0:2], (1, 1))


class SplitProcessingModulesTests(unittest.TestCase):
    def test_process_raw_reexports_split_module_symbols(self) -> None:
        self.assertIs(process_raw.normalize_whitespace, normalize_whitespace)
        self.assertIs(process_raw.strip_html, strip_html)
        self.assertIs(process_raw.build_clean_document_text, build_clean_document_text)
        self.assertIs(process_raw.ExtractedSkill, ExtractedSkill)
        self.assertIs(process_raw.SkillExtractor, SkillExtractor)
        self.assertIs(process_raw.normalize_job_title, split_normalize_job_title)
        self.assertIs(process_raw.is_ict_related_job_title, split_is_ict_related_job_title)
        self.assertIs(process_raw.AnalyticsLoader, SplitAnalyticsLoader)
        self.assertIs(process_raw.map_role_category, split_map_role_category)
        self.assertIs(process_raw.ROLE_CATEGORY_RULES, ROLE_CATEGORY_RULES)
        self.assertIs(process_raw.extract_salary_range, extract_salary_range)
        self.assertIs(process_raw.normalize_seniority_level, normalize_seniority_level)
        self.assertIs(process_raw.normalize_employment_type, normalize_employment_type)
        self.assertIs(process_raw.normalize_location, split_normalize_location)
        self.assertIs(process_raw.parse_posted_date, parse_posted_date)
        self.assertIs(process_raw.determine_is_active, determine_is_active)
        self.assertIs(process_raw.normalize_company_name, split_normalize_company_name)
        self.assertIs(process_raw.extract_company_name, split_extract_company_name)
        self.assertIs(process_raw.ensure_companies_schema, ensure_companies_schema)

    def test_split_modules_end_to_end_behaviors(self) -> None:
        payload = {
            "title": "  Senior Cloud Engineer (Contract)  ",
            "description_html": "<p>Build <b>AWS</b> &amp; Kubernetes platforms. Show more</p><script>bad()</script>",
            "salary": "RM 120,000 - RM 144,000 per annum",
            "listed_text": "2 weeks ago",
            "expires_at": "2026-12-01T00:00:00Z",
        }
        clean_doc = build_clean_document_text(payload)
        self.assertIn("Build AWS & Kubernetes platforms.", clean_doc)
        self.assertNotIn("Show more", clean_doc)
        self.assertNotIn("bad()", clean_doc)

        skills = SkillExtractor().extract(clean_doc)
        skill_names = {s.skill_name for s in skills}
        self.assertIn("AWS", skill_names)
        self.assertIn("Kubernetes", skill_names)

        self.assertEqual(
            extract_salary_range(payload, clean_doc),
            (Decimal("10000.00"), Decimal("12000.00")),
        )
        self.assertEqual(normalize_seniority_level(payload["title"], payload, clean_doc), "Senior")
        self.assertEqual(normalize_employment_type(payload["title"], payload), "Contract")
        self.assertEqual(parse_posted_date(payload, date(2026, 11, 24)), date(2026, 11, 10))
        self.assertTrue(
            determine_is_active(payload, datetime(2026, 11, 24, tzinfo=timezone.utc))
        )
        self.assertFalse(
            determine_is_active(payload, datetime(2026, 12, 5, tzinfo=timezone.utc))
        )


class IsIctRelatedJobTitleTests(unittest.TestCase):
    def test_rejects_non_ict_job_titles(self) -> None:
        non_ict_titles = [
            "Retail Associate (Time Zone Ice-watch) - IOI CITY MALL",
            "Senior Retail Associate (Time Zone Ice-watch) - SEREMBAN 2",
            "Supervisor (Time Zone/ Ice-watch) - Seremban 2",
            "Part-Time Sales Executive - Ice Cream (Outdoor Sales)",
            "IT Sales Manager (Government Sector)",
            "Sales Manager (Cybersecurity/IT)",
            "IT Outdoor Sales (Photocopier Distributor and Solutions Provider | Printing and Office Technology)",
            "Senior / Sales Executive (ICT / IT / Cloud Solutions)",
            "Associate Client Manager (IT Sales)",
            "Business Development Executive",
            "Business Development Manager - (IT NextGen Infrastructure)",
            "ICT Channel Manager",
            "Secondary ICT Teacher",
            "Primary Teacher (KSSR ICT)",
            "ICT & Art Teacher",
            "English/Mandarin/ICT/Science Teacher",
            "Admission Executive & Teacher - English/Maths/ICT/Physics/Chemistry/Biology/PE",
            "Programme Manager - School of Information Technology (Head of IT School)",
            "Procurement Specialist",
            "IT Procurement Manager",
            "Purchasing Specialist",
            "HR Executive",
            "Human Resources Manager",
            "Recruitment Coordinator",
            "IT Recruiter",
            "Talent Acquisition Specialist",
            "Service Crew (KyoChon ICT Central)",
            "Kitchen Crew",
            "Restaurant Crew",
            "Technical Assistant",
            "CONSTRUCTION MANAGER - (DATA CENTER -IT / ICT / Fiber Optic)",
            "Senior Contract Executive (ELV/ICT)",
            "Accountant",
            "Admin Clerk",
            "Digital Marketing Executive",
            "",
            None,
        ]
        for title in non_ict_titles:
            with self.subTest(title=title):
                self.assertFalse(is_ict_related_job_title(title))

        self.assertFalse(
            is_ict_related_job_title(
                "Service Crew (KyoChon ICT Central)",
                company="KyoChon Sdn Bhd",
            )
        )

    def test_accepts_ict_job_titles_including_edge_cases(self) -> None:
        ict_titles = [
            "Software Engineer",
            "C# Developer",
            "C++ Engineer",
            ".NET Developer",
            "ASP.NET Core Developer",
            "Senior Cloud Engineer",
            "Cybersecurity Analyst",
            "Data Scientist",
            "Data Engineer",
            "IT Director",
            "Senior IT Manager (Education)",
            "IT Technical Trainer",
            "Presales Engineer",
            "Pre-Sales Consultant",
            "Salesforce Developer",
            "HRIS Analyst",
            "HR Systems Engineer",
            "SAP HR Consultant",
            "SAP Retail Consultant",
            "Retail IT Support",
            "Technical Account Manager",
            "Supply Chain Data Analyst",
            "Project Manager",
            "IT Project Manager (Software Delivery)",
            "Helpdesk Specialist",
            "Data Center Technician",
            "UI/UX Designer",
            "QA Engineer",
            "DevOps Engineer",
            "Network Engineer",
            "M365 Business Analyst",
            "AI Executive",
        ]
        for title in ict_titles:
            with self.subTest(title=title):
                self.assertTrue(is_ict_related_job_title(title))

    def test_process_raw_postings_skips_non_ict_and_marks_processed(self) -> None:
        raw_rows = [
            (
                10,
                "maukerja",
                "mk-retail-1",
                "https://www.maukerja.my/en/job/mk-retail-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Retail Associate (Time Zone Ice-watch) - IOI CITY MALL",
                    "company": "Habib Jewels Sdn Bhd",
                    "description": "Greet customers and assist with watch sales.",
                },
            ),
            (
                11,
                "jobstreet",
                "js-teacher-1",
                "https://my.jobstreet.com/job/js-teacher-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Secondary ICT Teacher",
                    "company": "Collinz International",
                    "description": "Teach ICT classes to secondary students.",
                },
            ),
            (
                12,
                "maukerja",
                "mk-proc-1",
                "https://www.maukerja.my/en/job/mk-proc-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Procurement Specialist (Mandarin Speaker)",
                    "company": "One Hope Charity",
                    "description": "Manage purchasing and vendor quotations.",
                },
            ),
            (
                13,
                "maukerja",
                "mk-hr-1",
                "https://www.maukerja.my/en/job/mk-hr-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Recruitment Coordinator - Mandarin/Cantonese",
                    "company": "Tech Mahindra ICT Services Sdn Bhd",
                    "description": "Coordinate HR recruitment pipelines.",
                },
            ),
            (
                14,
                "jobstreet",
                "js-sales-1",
                "https://my.jobstreet.com/job/js-sales-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Sales Manager (Cybersecurity/IT)",
                    "company": "Elitez Pte Ltd",
                    "description": "Drive enterprise sales targets.",
                },
            ),
            (
                15,
                "maukerja",
                "mk-crew-1",
                "https://www.maukerja.my/en/job/mk-crew-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Service Crew (KyoChon ICT Central)",
                    "company": "KyoChon Sdn Bhd",
                    "description": "Serve guests at KyoChon outlet.",
                },
            ),
            (
                16,
                "linkedin",
                "li-ict-1",
                "https://my.linkedin.com/jobs/view/li-ict-1",
                datetime(2026, 11, 24, tzinfo=timezone.utc),
                {
                    "title": "Senior Cloud Engineer (RM 10,000 - RM 14,000)",
                    "company": "Acme Cloud Sdn Bhd",
                    "location": "Kuala Lumpur, Malaysia",
                    "description": "Build AWS and Kubernetes infrastructure.",
                },
            ),
        ]

        fact_rows: list[tuple[object, ...]] = []
        companies_rows: list[tuple[int, str]] = []
        processed_ids: list[int] = []
        commit_count = 0

        class FilterPipelineCursor:
            def __init__(self) -> None:
                self._one: tuple[object, ...] | None = None
                self._all: list[tuple[object, ...]] = []

            def __enter__(self) -> "FilterPipelineCursor":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def execute(self, sql: str, params: tuple[object, ...] = ()) -> None:
                if "to_regclass('public.companies')" in sql:
                    self._one = ("companies",)
                elif "information_schema.columns" in sql:
                    self._one = (1,)
                elif "FROM raw_postings" in sql and "WHERE COALESCE(processed" in sql:
                    self._all = raw_rows
                elif "FROM postings_fact pf" in sql:
                    self._all = []
                elif "SELECT company_id" in sql:
                    target = str(params[0]).lower()
                    cid = next((i for i, n in companies_rows if n.lower() == target), None)
                    self._one = (cid,) if cid is not None else None
                elif "INSERT INTO companies" in sql:
                    cid = len(companies_rows) + 1
                    companies_rows.append((cid, str(params[0])))
                    self._one = (cid,)
                elif "SELECT location_id" in sql or "SELECT role_category_id" in sql or "SELECT skill_id" in sql:
                    self._one = None
                elif "INSERT INTO locations" in sql or "INSERT INTO role_categories" in sql or "INSERT INTO skills" in sql:
                    self._one = (1,)
                elif "INSERT INTO postings_fact" in sql:
                    fact_rows.append(params)
                    self._one = (len(fact_rows),)
                elif "UPDATE raw_postings" in sql and "SET processed = TRUE" in sql:
                    processed_ids.append(int(params[0]))

            def executemany(self, sql: str, seq: object) -> None:
                pass

            def fetchone(self) -> tuple[object, ...] | None:
                return self._one

            def fetchall(self) -> list[tuple[object, ...]]:
                return self._all

        class FilterPipelineConn:
            def __enter__(self) -> "FilterPipelineConn":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def cursor(self) -> FilterPipelineCursor:
                return FilterPipelineCursor()

            def commit(self) -> None:
                nonlocal commit_count
                commit_count += 1

            def rollback(self) -> None:
                pass

        with (
            patch("processing.pipeline.psycopg.connect", return_value=FilterPipelineConn()),
            patch.object(SkillExtractor, "extract", wraps=SkillExtractor().extract) as mock_extract,
        ):
            stats = process_raw_postings("dbname=mock")

        self.assertEqual(stats["fetched"], 7)
        self.assertEqual(stats["loaded"], 1)
        self.assertEqual(stats["non_ict_skipped"], 6)
        self.assertEqual(stats["duplicates_skipped"], 0)
        self.assertEqual(stats["failed"], 0)
        # Only the valid ICT posting was stored in postings_fact and ran skill extraction
        self.assertEqual(len(fact_rows), 1)
        self.assertEqual(fact_rows[0][0], 16)
        self.assertEqual(fact_rows[0][4], "Senior Cloud Engineer")
        self.assertEqual(companies_rows, [(1, "Acme Cloud Sdn Bhd")])
        self.assertEqual(mock_extract.call_count, 1)
        # Every skipped and loaded raw_posting row was marked processed=TRUE and committed (plus 1 schema check commit)
        self.assertEqual(processed_ids, [10, 11, 12, 13, 14, 15, 16])
        self.assertEqual(commit_count, 8)


if __name__ == "__main__":
    unittest.main()

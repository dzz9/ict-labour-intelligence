from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

_SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from common.config import DEFAULT_CONFIG_PATH, load_config
from common.db import get_database_url, load_db_dsn
import scraper.collector as collector
import scraper.scrape_maukerja as scrape_maukerja


class ConfigAndCollectDataTests(unittest.TestCase):
    def test_database_url_reads_env_and_dotenv_and_rejects_missing(self) -> None:
        env_url = "postgresql://collector:sec%25ret100%25@db.internal:5433/ict_db?sslmode=require"
        with patch.dict(os.environ, {"DATABASE_URL": env_url}, clear=True):
            self.assertEqual(get_database_url(), env_url)
            self.assertEqual(load_db_dsn(), env_url)

        with tempfile.TemporaryDirectory() as tmp_dir:
            dotenv_path = Path(tmp_dir) / ".env"
            dotenv_path.write_text(
                "# Local database URI\n"
                'DATABASE_URL="postgresql://dev:devpass@localhost:5432/ict_dev?sslmode=prefer"\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                dsn = load_db_dsn(dotenv_path=dotenv_path)
                self.assertEqual(
                    dsn,
                    "postgresql://dev:devpass@localhost:5432/ict_dev?sslmode=prefer",
                )

            with patch.dict(os.environ, {"DATABASE_URL": env_url}, clear=True):
                # Real environment variables must take precedence over .env
                self.assertEqual(load_db_dsn(dotenv_path=dotenv_path), env_url)

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                get_database_url()

    def test_settings_ini_contains_no_database_credentials(self) -> None:
        config = load_config(DEFAULT_CONFIG_PATH)
        self.assertFalse(config.has_section("postgresql"))
        self.assertFalse(config.has_section("database"))
        for section in config.sections():
            self.assertNotIn("password", dict(config.items(section)))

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
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://mock:mock@localhost:5432/mock"}),
            patch("scraper.collector.psycopg.connect", side_effect=lambda dsn: RecordingConn()),
            patch("scraper.collector.scrape_jobstreet_jobs", side_effect=fake_jobstreet),
            patch("scraper.collector.scrape_linkedin_jobs", side_effect=fake_linkedin),
            patch("scraper.collector.scrape_maukerja_jobs", side_effect=fake_maukerja),
        ):
            summary = collector.collect_data()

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
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://mock:mock@localhost:5432/mock"}),
            patch("scraper.collector.psycopg.connect", side_effect=lambda dsn: RecordingConn()),
            patch("scraper.collector.scrape_jobstreet_jobs", side_effect=ok_jobstreet),
            patch("scraper.collector.scrape_linkedin_jobs", side_effect=failing_linkedin),
            patch("scraper.collector.scrape_maukerja_jobs", side_effect=ok_maukerja),
        ):
            summary = collector.collect_data()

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

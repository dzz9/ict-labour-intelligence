from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
import configparser
import json
import logging
from pathlib import Path
from typing import Any

import psycopg

from common.config import DEFAULT_CONFIG_PATH, load_config
from common.db import get_database_url
from scraper.scrape_jobstreet import SOURCE as JOBSTREET_SOURCE, scrape_jobstreet_jobs
from scraper.scrape_linkedin import SOURCE as LINKEDIN_SOURCE, scrape_linkedin_jobs
from scraper.scrape_maukerja import SOURCE as MAUKERJA_SOURCE, scrape_maukerja_jobs

logger = logging.getLogger(__name__)

BULK_INSERT_RAW_POSTINGS_SQL = """
    INSERT INTO raw_postings (
        source,
        source_posting_id,
        url,
        raw_json,
        processed
    )
    SELECT
        incoming.source,
        incoming.source_posting_id,
        incoming.url,
        incoming.raw_json::jsonb,
        FALSE
    FROM UNNEST(
        %s::varchar[],
        %s::varchar[],
        %s::text[],
        %s::text[]
    ) AS incoming(source, source_posting_id, url, raw_json)
    WHERE NOT EXISTS (
        SELECT 1
        FROM raw_postings existing
        WHERE existing.source = incoming.source
          AND existing.source_posting_id = incoming.source_posting_id
    )
    ON CONFLICT DO NOTHING;
"""


def build_shared_scraper_kwargs(config: configparser.ConfigParser) -> dict[str, Any]:
    """Extract shared browser and rate-limiting settings from [scraper] in settings.ini."""
    return {
        "headless": config.getboolean("scraper", "headless", fallback=True),
        "user_agent": config.get(
            "scraper",
            "user_agent",
            fallback=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        ),
        "viewport_width": config.getint("scraper", "viewport_width", fallback=1366),
        "viewport_height": config.getint("scraper", "viewport_height", fallback=768),
        "locale": config.get("scraper", "locale", fallback="en-MY"),
        "timezone_id": config.get("scraper", "timezone_id", fallback="Asia/Kuala_Lumpur"),
        "accept_language": config.get(
            "scraper", "accept_language", fallback="en-MY,en-US;q=0.9,en;q=0.8"
        ),
        "max_retries": config.getint("scraper", "max_retries", fallback=3),
        "min_delay_seconds": config.getfloat("scraper", "min_delay_seconds", fallback=1.5),
        "max_delay_seconds": config.getfloat("scraper", "max_delay_seconds", fallback=2.5),
    }


def fetch_existing_posting_ids_by_source(
    conn: psycopg.Connection,
    sources: Sequence[str],
) -> dict[str, set[str]]:
    """Fetch existing source_posting_id sets grouped by source from raw_postings."""
    grouped: dict[str, set[str]] = {source: set() for source in sources}
    if not sources:
        return grouped

    query = """
        SELECT source, source_posting_id
        FROM raw_postings
        WHERE source = ANY(%s);
    """
    with conn.cursor() as cur:
        cur.execute(query, (list(sources),))
        for source, posting_id in cur.fetchall():
            if source and posting_id:
                grouped.setdefault(source, set()).add(posting_id)
    return grouped


def deduplicate_postings(postings: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate scraped posting records in-memory by (source, source_posting_id)."""
    unique_postings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for item in postings:
        source = str(item.get("source") or "").strip().lower()
        posting_id = str(item.get("source_posting_id") or "").strip()
        url = str(item.get("url") or "").strip()
        raw_json = item.get("raw_json")
        if not source or not posting_id or not url or not isinstance(raw_json, dict):
            continue

        key = (source, posting_id)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_postings.append(
            {
                "source": source,
                "source_posting_id": posting_id,
                "url": url,
                "raw_json": raw_json,
            }
        )

    return unique_postings


def insert_postings_single_query(
    conn: psycopg.Connection,
    postings: Sequence[dict[str, Any]],
) -> int:
    """Insert all scraped postings across sources into raw_postings in a single SQL query."""
    unique_postings = deduplicate_postings(postings)
    if not unique_postings:
        return 0

    sources = [p["source"] for p in unique_postings]
    posting_ids = [p["source_posting_id"] for p in unique_postings]
    urls = [p["url"] for p in unique_postings]
    raw_jsons = [json.dumps(p["raw_json"]) for p in unique_postings]

    with conn.cursor() as cur:
        cur.execute(
            BULK_INSERT_RAW_POSTINGS_SQL,
            (sources, posting_ids, urls, raw_jsons),
        )
        inserted_count = cur.rowcount or 0
    conn.commit()
    return inserted_count


async def run_scrapers_in_parallel(
    config: configparser.ConfigParser,
    existing_by_source: dict[str, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Run all site scrapers concurrently in parallel and combine their returned postings."""
    shared_kwargs = build_shared_scraper_kwargs(config)
    existing_lookup = existing_by_source or {}

    jobstreet_kwargs = {
        **shared_kwargs,
        "base_url": config.get(
            "jobstreet",
            "base_url",
            fallback="https://my.jobstreet.com/ict-jobs/in-Malaysia",
        ),
        "max_pages": config.getint("jobstreet", "max_pages", fallback=3),
    }
    linkedin_kwargs = {
        **shared_kwargs,
        "base_url": config.get(
            "linkedin",
            "base_url",
            fallback="https://my.linkedin.com/jobs/search?keywords=ict&location=Malaysia",
        ),
        "scroll_iterations": config.getint("linkedin", "scroll_iterations", fallback=3),
    }
    maukerja_kwargs = {
        **shared_kwargs,
        "base_url": config.get(
            "maukerja",
            "base_url",
            fallback="https://www.maukerja.my/en/jobsearch/ict-jobs-in-malaysia",
        ),
        "max_pages": config.getint("maukerja", "max_pages", fallback=3),
    }

    scraper_tasks = [
        (
            JOBSTREET_SOURCE,
            scrape_jobstreet_jobs(
                existing_posting_ids=existing_lookup.get(JOBSTREET_SOURCE, set()),
                **jobstreet_kwargs,
            ),
        ),
        (
            LINKEDIN_SOURCE,
            scrape_linkedin_jobs(
                existing_posting_ids=existing_lookup.get(LINKEDIN_SOURCE, set()),
                **linkedin_kwargs,
            ),
        ),
        (
            MAUKERJA_SOURCE,
            scrape_maukerja_jobs(
                existing_posting_ids=existing_lookup.get(MAUKERJA_SOURCE, set()),
                **maukerja_kwargs,
            ),
        ),
    ]

    results = await asyncio.gather(
        *(coro for _, coro in scraper_tasks),
        return_exceptions=True,
    )

    combined_postings: list[dict[str, Any]] = []
    errors: list[tuple[str, BaseException]] = []

    for (source_name, _), result in zip(scraper_tasks, results):
        if isinstance(result, BaseException):
            logger.error("Scraper '%s' failed: %s", source_name, result, exc_info=result)
            errors.append((source_name, result))
            continue

        logger.info("Scraper '%s' returned %d posting(s).", source_name, len(result))
        combined_postings.extend(result)

    if len(errors) == len(scraper_tasks):
        first_source, first_exc = errors[0]
        raise RuntimeError(f"All scrapers failed (first error in {first_source}): {first_exc}") from first_exc

    return combined_postings


async def collect_data_async(
    config_path: str | Path | None = None,
    dsn: str | None = None,
) -> dict[str, int]:
    """Load scraper settings, connect via DATABASE_URL, run scrapers in parallel, and batch-insert postings."""
    resolved_path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    config = load_config(resolved_path)
    resolved_dsn = get_database_url(dsn)

    with psycopg.connect(resolved_dsn) as conn:
        existing_by_source = fetch_existing_posting_ids_by_source(
            conn, [JOBSTREET_SOURCE, LINKEDIN_SOURCE, MAUKERJA_SOURCE]
        )

    scraped_postings = await run_scrapers_in_parallel(
        config=config,
        existing_by_source=existing_by_source,
    )
    unique_postings = deduplicate_postings(scraped_postings)

    if not unique_postings:
        logger.info("No new postings returned by scrapers; skipping database insert.")
        return {"collected": len(scraped_postings), "unique": 0, "inserted": 0}

    with psycopg.connect(resolved_dsn) as conn:
        inserted_count = insert_postings_single_query(conn, unique_postings)

    logger.info(
        "Data collection complete: collected=%d unique=%d inserted=%d",
        len(scraped_postings),
        len(unique_postings),
        inserted_count,
    )
    return {
        "collected": len(scraped_postings),
        "unique": len(unique_postings),
        "inserted": inserted_count,
    }


def collect_data(
    config_path: str | Path | None = None,
    dsn: str | None = None,
) -> dict[str, int]:
    """Synchronous entrypoint for running parallel job collection and single-query DB insertion."""
    return asyncio.run(collect_data_async(config_path=config_path, dsn=dsn))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect ICT job postings in parallel and batch-insert into PostgreSQL."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to settings.ini containing scraper runtime settings (DB credentials use DATABASE_URL).",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    logging.basicConfig(
        level=config.get("processing", "log_level", fallback="INFO"),
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    collect_data(config_path=args.config)


if __name__ == "__main__":
    main()

import argparse
from datetime import date, datetime
import json
import logging
import os
from typing import Any

import psycopg

from common.config import load_config
from common.db import get_database_url
from processing.active_status import determine_is_active
from processing.analytics_loader import AnalyticsLoader
from processing.clean_text import build_clean_document_text, strip_html
from processing.company import extract_company_name, normalize_company_name
from processing.employment_type import normalize_employment_type
from processing.job_title import is_ict_related_job_title, normalize_job_title
from processing.location import normalize_location
from processing.posted_date import parse_posted_date
from processing.role_category import ROLE_CATEGORY_RULES, map_role_category
from processing.salary import extract_salary_range
from processing.schema import ensure_companies_schema
from processing.seniority import normalize_seniority_level
from processing.skill_extractor import ExtractedSkill, SkillExtractor
from processing.whitespace import normalize_whitespace

__all__ = [
    "AnalyticsLoader",
    "ExtractedSkill",
    "ROLE_CATEGORY_RULES",
    "SkillExtractor",
    "backfill_companies",
    "backfill_normalized_job_titles",
    "backfill_normalized_locations",
    "build_clean_document_text",
    "determine_is_active",
    "ensure_companies_schema",
    "extract_company_name",
    "extract_salary_range",
    "fetch_unprocessed_raw_postings",
    "get_existing_portal_posting_map",
    "is_ict_related_job_title",
    "main",
    "map_role_category",
    "normalize_company_name",
    "normalize_employment_type",
    "normalize_job_title",
    "normalize_location",
    "normalize_seniority_level",
    "normalize_whitespace",
    "parse_posted_date",
    "process_raw_postings",
    "strip_html",
]

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 2.1 Clean & Deduplicate Data
# ---------------------------------------------------------------------------


def fetch_unprocessed_raw_postings(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Load all unprocessed rows from raw_postings ordered chronologically."""
    query = """
        SELECT raw_posting_id, source, source_posting_id, url, scraped_at, raw_json
        FROM raw_postings
        WHERE COALESCE(processed, FALSE) = FALSE
        ORDER BY scraped_at ASC NULLS LAST, raw_posting_id ASC;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()

    records: list[dict[str, Any]] = []
    for raw_posting_id, source, source_posting_id, url, scraped_at, raw_json in rows:
        if isinstance(raw_json, str):
            try:
                payload = json.loads(raw_json)
            except json.JSONDecodeError:
                payload = {}
        elif isinstance(raw_json, dict):
            payload = raw_json
        else:
            payload = {}

        records.append(
            {
                "raw_posting_id": raw_posting_id,
                "source": (source or "").strip().lower(),
                "source_posting_id": (source_posting_id or "").strip(),
                "url": (url or "").strip(),
                "scraped_at": scraped_at,
                "raw_json": payload,
            }
        )
    return records


def get_existing_portal_posting_map(conn: psycopg.Connection) -> dict[tuple[str, str], int]:
    """Return mapping of (source, source_posting_id) -> posting_id already in postings_fact."""
    query = """
        SELECT LOWER(rp.source), rp.source_posting_id, pf.posting_id
        FROM postings_fact pf
        JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
        WHERE rp.source_posting_id IS NOT NULL;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        return {(row[0], row[1]): row[2] for row in cur.fetchall()}


# ---------------------------------------------------------------------------
# Main ETL orchestration
# ---------------------------------------------------------------------------


def process_raw_postings(
    dsn: str | None = None,
    *,
    reprocess_unloaded: bool = False,
) -> dict[str, int]:
    """Run sub-processes 2.1 through 2.4 over all unprocessed raw_postings records."""
    stats = {
        "fetched": 0,
        "loaded": 0,
        "duplicates_skipped": 0,
        "non_ict_skipped": 0,
        "skills_linked": 0,
        "failed": 0,
    }

    extractor = SkillExtractor()

    with psycopg.connect(get_database_url(dsn)) as conn:
        ensure_companies_schema(conn)
        if reprocess_unloaded:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE raw_postings rp
                    SET processed = FALSE
                    WHERE processed = TRUE
                      AND NOT EXISTS (
                          SELECT 1
                          FROM postings_fact pf
                          JOIN raw_postings pf_rp ON pf_rp.raw_posting_id = pf.raw_posting_id
                          WHERE pf.raw_posting_id = rp.raw_posting_id
                             OR (
                                 LOWER(pf_rp.source) = LOWER(rp.source)
                                 AND pf_rp.source_posting_id = rp.source_posting_id
                             )
                      );
                    """
                )
            conn.commit()

        raw_records = fetch_unprocessed_raw_postings(conn)
        stats["fetched"] = len(raw_records)
        if not raw_records:
            logger.info("No unprocessed records found in raw_postings.")
            return stats

        existing_portal_map = get_existing_portal_posting_map(conn)
        loader = AnalyticsLoader(conn)

        for record in raw_records:
            raw_posting_id = record["raw_posting_id"]
            source = record["source"]
            source_posting_id = record["source_posting_id"]
            scraped_at: datetime | None = record["scraped_at"]
            payload: dict[str, Any] = record["raw_json"]

            collected_date = scraped_at.date() if isinstance(scraped_at, datetime) else date.today()
            is_active = determine_is_active(payload, scraped_at)
            portal_key = (source, source_posting_id) if source_posting_id else None

            try:
                company_name = extract_company_name(payload)

                # 2.1 Deduplicate by unique portal posting ID
                if portal_key and portal_key in existing_portal_map:
                    company_id = loader.get_or_create_company(company_name)
                    loader.update_existing_posting_status(
                        posting_id=existing_portal_map[portal_key],
                        collected_date=collected_date,
                        is_active=is_active,
                        company_id=company_id,
                    )
                    loader.mark_raw_processed(raw_posting_id)
                    conn.commit()
                    stats["duplicates_skipped"] += 1
                    continue

                # 2.1 Skip postings with titles unrelated to the ICT field
                raw_title = normalize_whitespace(payload.get("title"))
                job_title = normalize_job_title(raw_title, company=company_name)
                if not is_ict_related_job_title(job_title):
                    loader.mark_raw_processed(raw_posting_id)
                    conn.commit()
                    stats["non_ict_skipped"] += 1
                    logger.debug(
                        "Skipping non-ICT raw_posting_id=%s (%s:%s): %r",
                        raw_posting_id,
                        source,
                        source_posting_id,
                        job_title or raw_title,
                    )
                    continue

                # 2.1 Clean HTML & boilerplate
                clean_text = build_clean_document_text(payload)

                # 2.2 Extract skills (Regex + spaCy NLP)
                extracted_skills = extractor.extract(clean_text)

                # 2.3 Normalize attributes & metadata
                job_title = job_title or "Untitled Position"
                role_category_name = map_role_category(job_title, payload)
                salary_min, salary_max = extract_salary_range(payload, clean_text)
                seniority_level = normalize_seniority_level(raw_title, payload, clean_text)
                employment_type = normalize_employment_type(raw_title, payload)
                city, state = normalize_location(payload)
                posted_date = parse_posted_date(payload, collected_date)

                # 2.4 Load dimensions, postings_fact, posting_skills, and flag processed
                company_id = loader.get_or_create_company(company_name)
                location_id = loader.get_or_create_location(city, state)
                role_category_id = loader.get_or_create_role_category(role_category_name)
                posting_id = loader.insert_posting_fact(
                    raw_posting_id=raw_posting_id,
                    company_id=company_id,
                    role_category_id=role_category_id,
                    location_id=location_id,
                    job_title=job_title,
                    seniority_level=seniority_level,
                    employment_type=employment_type,
                    salary_min=salary_min,
                    salary_max=salary_max,
                    posted_date=posted_date,
                    collected_date=collected_date,
                    is_active=is_active,
                )
                loader.insert_posting_skills(posting_id, extracted_skills)
                loader.mark_raw_processed(raw_posting_id)
                conn.commit()

                if portal_key:
                    existing_portal_map[portal_key] = posting_id

                stats["loaded"] += 1
                stats["skills_linked"] += len(extracted_skills)
            except Exception as exc:
                conn.rollback()
                stats["failed"] += 1
                logger.exception(
                    "Failed processing raw_posting_id=%s (%s:%s): %s",
                    raw_posting_id,
                    source,
                    source_posting_id,
                    exc,
                )

    logger.info(
        "Processing complete: fetched=%d loaded=%d duplicates_skipped=%d non_ict_skipped=%d skills_linked=%d failed=%d",
        stats["fetched"],
        stats["loaded"],
        stats["duplicates_skipped"],
        stats["non_ict_skipped"],
        stats["skills_linked"],
        stats["failed"],
    )
    return stats


def backfill_normalized_job_titles(dsn: str | None = None) -> dict[str, int]:
    """Re-normalize job_title on existing postings_fact rows from raw_postings."""
    stats = {"checked": 0, "updated": 0}
    with psycopg.connect(get_database_url(dsn)) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.job_title, rp.raw_json
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[str, int]] = []
            for posting_id, current_title, raw_json in rows:
                if isinstance(raw_json, str):
                    try:
                        payload = json.loads(raw_json)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(raw_json, dict):
                    payload = raw_json
                else:
                    payload = {}

                raw_title = payload.get("title") if isinstance(payload.get("title"), str) else None
                company_name = extract_company_name(payload)
                normalized = (normalize_job_title(raw_title, company=company_name) or "Untitled Position")[:200]
                if normalized != current_title:
                    updates.append((normalized, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET job_title = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)
        conn.commit()

    logger.info(
        "Backfill job titles complete: checked=%d updated=%d",
        stats["checked"],
        stats["updated"],
    )
    return stats


def backfill_normalized_locations(dsn: str | None = None) -> dict[str, int]:
    """Re-normalize locations on existing postings_fact rows from raw_postings and prune unused locations."""
    stats = {"checked": 0, "updated": 0, "orphans_deleted": 0}
    with psycopg.connect(get_database_url(dsn)) as conn:
        loader = AnalyticsLoader(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.location_id, rp.raw_json
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[int, int]] = []
            for posting_id, current_location_id, raw_json in rows:
                if isinstance(raw_json, str):
                    try:
                        payload = json.loads(raw_json)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(raw_json, dict):
                    payload = raw_json
                else:
                    payload = {}

                city, state = normalize_location(payload)
                new_location_id = loader.get_or_create_location(city, state)
                if new_location_id != current_location_id:
                    updates.append((new_location_id, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET location_id = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)

            cur.execute(
                """
                DELETE FROM locations l
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM postings_fact pf
                    WHERE pf.location_id = l.location_id
                );
                """
            )
            stats["orphans_deleted"] = cur.rowcount or 0
        conn.commit()

    logger.info(
        "Backfill locations complete: checked=%d updated=%d orphans_deleted=%d",
        stats["checked"],
        stats["updated"],
        stats["orphans_deleted"],
    )
    return stats


def backfill_companies(dsn: str | None = None) -> dict[str, int]:
    """Extract companies for existing postings_fact rows from raw_postings and prune unused companies."""
    stats = {"checked": 0, "updated": 0, "orphans_deleted": 0}
    with psycopg.connect(get_database_url(dsn)) as conn:
        ensure_companies_schema(conn)
        loader = AnalyticsLoader(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.company_id, rp.raw_json
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[int, int]] = []
            for posting_id, current_company_id, raw_json in rows:
                if isinstance(raw_json, str):
                    try:
                        payload = json.loads(raw_json)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(raw_json, dict):
                    payload = raw_json
                else:
                    payload = {}

                company_name = extract_company_name(payload)
                new_company_id = loader.get_or_create_company(company_name)
                if new_company_id != current_company_id:
                    updates.append((new_company_id, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET company_id = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)

            cur.execute(
                """
                DELETE FROM companies c
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM postings_fact pf
                    WHERE pf.company_id = c.company_id
                );
                """
            )
            stats["orphans_deleted"] = cur.rowcount or 0
        conn.commit()

    logger.info(
        "Backfill companies complete: checked=%d updated=%d orphans_deleted=%d",
        stats["checked"],
        stats["updated"],
        stats["orphans_deleted"],
    )
    return stats


def main() -> None:
    config = load_config()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL") or config.get("processing", "log_level", fallback="INFO"),
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    parser = argparse.ArgumentParser(
        description="Process raw ICT job postings into normalized analytics tables."
    )
    parser.add_argument(
        "--backfill-titles",
        action="store_true",
        help="Re-normalize job_title on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--backfill-locations",
        action="store_true",
        help="Re-normalize location_id on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--backfill-companies",
        action="store_true",
        help="Populate or re-normalize company_id on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--reprocess-unloaded",
        action="store_true",
        help="Also process raw_postings marked processed=TRUE that have no postings_fact row.",
    )
    args = parser.parse_args()
    if args.backfill_titles or args.backfill_locations or args.backfill_companies:
        if args.backfill_titles:
            backfill_normalized_job_titles()
        if args.backfill_locations:
            backfill_normalized_locations()
        if args.backfill_companies:
            backfill_companies()
    else:
        process_raw_postings(reprocess_unloaded=args.reprocess_unloaded)


if __name__ == "__main__":
    main()


"""Web scraping subsystem for collecting raw ICT job postings into PostgreSQL."""

from scraper.collector import (
    build_shared_scraper_kwargs,
    collect_data,
    collect_data_async,
    deduplicate_postings,
    fetch_existing_posting_ids_by_source,
    insert_postings_single_query,
    run_scrapers_in_parallel,
)
from scraper.scrape_jobstreet import SOURCE as JOBSTREET_SOURCE, scrape_jobstreet_jobs
from scraper.scrape_linkedin import SOURCE as LINKEDIN_SOURCE, scrape_linkedin_jobs
from scraper.scrape_maukerja import SOURCE as MAUKERJA_SOURCE, scrape_maukerja_jobs

__all__ = [
    "JOBSTREET_SOURCE",
    "LINKEDIN_SOURCE",
    "MAUKERJA_SOURCE",
    "build_shared_scraper_kwargs",
    "collect_data",
    "collect_data_async",
    "deduplicate_postings",
    "fetch_existing_posting_ids_by_source",
    "insert_postings_single_query",
    "run_scrapers_in_parallel",
    "scrape_jobstreet_jobs",
    "scrape_linkedin_jobs",
    "scrape_maukerja_jobs",
]

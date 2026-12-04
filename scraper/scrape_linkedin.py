from __future__ import annotations

import asyncio
from collections.abc import Collection
import random
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

from playwright.async_api import (
    APIRequestContext,
    BrowserContext,
    Page,
    Response,
    async_playwright,
)

SOURCE = "linkedin"
DEFAULT_BASE_URL = "https://my.linkedin.com/jobs/search?keywords=ict&location=Malaysia"
DEFAULT_SCROLL_ITERATIONS = 3
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
# my.linkedin.com ignores Accept-Language: en-MY and defaults guests to ms-my; en-us is its supported English cookie.
LINKEDIN_LANG_COOKIE = {
    "name": "lang",
    "value": "v=2&lang=en-us",
    "domain": ".linkedin.com",
    "path": "/",
    "secure": True,
    "sameSite": "None",
}


def clean_url(url: str) -> str:
    """Strip tracking query parameters from a URL."""
    if not url:
        return ""
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def extract_posting_id(card_urn: str | None, url: str) -> str | None:
    """Extract LinkedIn numeric job ID or slug from URN or URL."""
    if card_urn:
        match = re.search(r"jobPosting:(\d+)", card_urn)
        if match:
            return match.group(1)
    if url:
        match = re.search(r"-(\d+)(?:[/?#]|$)|/view/(\d+)", url)
        if match:
            return match.group(1) or match.group(2)
        path = urlparse(url).path.rstrip("/")
        if path:
            return path.split("/")[-1]
    return None


async def fetch_job_detail(
    request_context: APIRequestContext,
    detail_url: str,
    context: BrowserContext | None = None,
    max_retries: int = 3,
) -> tuple[int, str, str]:
    """Fetch job detail HTML via APIRequestContext with 429/5xx retry backoff."""
    for attempt in range(max_retries + 1):
        response = await request_context.get(detail_url, timeout=30000)
        status_code = response.status
        final_url = response.url

        set_cookie = response.headers.get("set-cookie", "").lower()
        lang_cookie_match = re.search(r"(?:^|[\s,;\n])lang=([^;]+)", set_cookie)
        if lang_cookie_match and "en-us" not in lang_cookie_match.group(1):
            if context is not None:
                await context.add_cookies([LINKEDIN_LANG_COOKIE])
            if attempt < max_retries:
                await asyncio.sleep(random.uniform(1.0, 2.0))
                continue

        if status_code == 200 and "authwall" not in final_url:
            return status_code, final_url, await response.text()

        if (status_code == 429 or 500 <= status_code < 600) and attempt < max_retries:
            retry_after = response.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                delay = min(int(retry_after), 60) + random.uniform(0.5, 1.5)
            else:
                delay = (3 * (2**attempt)) + random.uniform(0.5, 1.5)
            await asyncio.sleep(delay)
            continue

        return status_code, final_url, await response.text()

    raise RuntimeError(f"Exhausted retries fetching {detail_url}")


async def navigate_with_retry(
    page: Page,
    url: str | None = None,
    max_retries: int = 3,
) -> Response:
    """Navigate to url (or reload current page if url is None) with 429/5xx backoff."""
    last_status: int | None = None
    for attempt in range(max_retries + 1):
        response = (
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if url is not None
            else await page.reload(wait_until="domcontentloaded", timeout=60000)
        )
        last_status = response.status if response else None

        if last_status == 200:
            return response

        if (last_status in (429, 999) or (last_status is not None and 500 <= last_status < 600)) and attempt < max_retries:
            delay = (5 * (2**attempt)) + random.uniform(0.5, 1.5)
            await asyncio.sleep(delay)
            continue

        raise RuntimeError(f"Failed loading {url or page.url}: HTTP {last_status}")

    raise RuntimeError(f"Exhausted retries loading {url or page.url}: HTTP {last_status}")


async def ensure_english_search_page(
    context: BrowserContext,
    page: Page,
    base_url: str = DEFAULT_BASE_URL,
    max_retries: int = 3,
) -> None:
    """Ensure LinkedIn serves the Malaysia search page and session in English."""
    await navigate_with_retry(page, base_url, max_retries=max_retries)
    html_lang = (await page.get_attribute("html", "lang") or "").strip().lower()

    await context.add_cookies([LINKEDIN_LANG_COOKIE])

    if not html_lang.startswith("en"):
        await asyncio.sleep(random.uniform(1.5, 2.5))
        await navigate_with_retry(page, max_retries=max_retries)
        html_lang = (await page.get_attribute("html", "lang") or "").strip().lower()
        if not html_lang.startswith("en"):
            raise RuntimeError(
                f"Expected English response page for en-MY locale, got html[lang]={html_lang!r}"
            )


async def scrape_linkedin_jobs(
    existing_posting_ids: Collection[str] | None = None,
    *,
    base_url: str = DEFAULT_BASE_URL,
    scroll_iterations: int = DEFAULT_SCROLL_ITERATIONS,
    headless: bool = True,
    user_agent: str = DEFAULT_USER_AGENT,
    viewport_width: int = 1366,
    viewport_height: int = 768,
    locale: str = "en-MY",
    timezone_id: str = "Asia/Kuala_Lumpur",
    accept_language: str = "en-MY,en-US;q=0.9,en;q=0.8",
    max_retries: int = 3,
    min_delay_seconds: float = 1.5,
    max_delay_seconds: float = 2.5,
) -> list[dict[str, Any]]:
    """Scrape LinkedIn ICT postings and return collected posting records."""
    existing_ids = set(existing_posting_ids or ())
    collected_postings: list[dict[str, Any]] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        try:
            context = await browser.new_context(
                user_agent=user_agent,
                viewport={"width": viewport_width, "height": viewport_height},
                locale=locale,
                timezone_id=timezone_id,
                extra_http_headers={
                    "Accept-Language": accept_language,
                    "Upgrade-Insecure-Requests": "1",
                },
            )
            await context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )

            page = await context.new_page()
            await ensure_english_search_page(
                context, page, base_url=base_url, max_retries=max_retries
            )
            await page.wait_for_selector("ul.jobs-search__results-list li", timeout=30000)

            for _ in range(scroll_iterations):
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(1500)

            cards = await page.query_selector_all("ul.jobs-search__results-list > li")
            jobs_to_fetch: list[dict[str, Any]] = []
            seen_posting_ids: set[str] = set()

            for card in cards:
                base_card = await card.query_selector("div.base-card") or card
                urn = await base_card.get_attribute("data-entity-urn")

                link_el = await card.query_selector(
                    "a.base-card__full-link, a.base-search-card__full-link"
                )
                raw_href = await link_el.get_attribute("href") if link_el else ""
                cleaned_href = clean_url(raw_href.strip()) if raw_href else ""

                title_el = await card.query_selector("h3.base-search-card__title")
                company_el = await card.query_selector("h4.base-search-card__subtitle")
                location_el = await card.query_selector("span.job-search-card__location")
                time_el = await card.query_selector("time")

                title = (await title_el.inner_text()).strip() if title_el else None
                company = (await company_el.inner_text()).strip() if company_el else None
                location = (await location_el.inner_text()).strip() if location_el else None
                listed_at = await time_el.get_attribute("datetime") if time_el else None
                listed_text = (await time_el.inner_text()).strip() if time_el else None

                posting_id = extract_posting_id(urn, cleaned_href)
                if not posting_id or not cleaned_href or posting_id in seen_posting_ids:
                    continue

                seen_posting_ids.add(posting_id)
                jobs_to_fetch.append(
                    {
                        "source_posting_id": posting_id,
                        "url": cleaned_href,
                        "entity_urn": urn,
                        "title": title,
                        "company": company,
                        "location": location,
                        "listed_at": listed_at,
                        "listed_text": listed_text,
                    }
                )

            new_jobs = [
                job
                for job in jobs_to_fetch
                if job["source_posting_id"] not in existing_ids
            ]
            skipped_count = len(jobs_to_fetch) - len(new_jobs)
            print(
                f"[linkedin] Found {len(jobs_to_fetch)} unique postings; "
                f"skipping {skipped_count} existing, fetching {len(new_jobs)} new."
            )

            if not new_jobs:
                return []

            # Parse guest HTML fragments with JS disabled so embedded redirect scripts cannot trigger navigation.
            parse_context = await browser.new_context(
                java_script_enabled=False,
                locale=locale,
                timezone_id=timezone_id,
            )
            try:
                detail_page = await parse_context.new_page()

                for job in new_jobs:
                    detail_url = (
                        f"https://my.linkedin.com/jobs-guest/jobs/api/jobPosting/"
                        f"{job['source_posting_id']}"
                    )
                    try:
                        status_code, final_url, raw_html = await fetch_job_detail(
                            context.request,
                            detail_url,
                            context=context,
                            max_retries=max_retries,
                        )
                        if status_code != 200 or "authwall" in final_url:
                            print(
                                f"[linkedin] Skipping job {job['source_posting_id']}: "
                                f"status={status_code}, url={final_url}"
                            )
                            await asyncio.sleep(random.uniform(min_delay_seconds, max_delay_seconds))
                            continue

                        await detail_page.set_content(
                            raw_html, wait_until="domcontentloaded"
                        )

                        desc_el = await detail_page.query_selector(
                            "div.show-more-less-html__markup, div.description__text"
                        )
                        description_html = (
                            await desc_el.inner_html() if desc_el else None
                        )
                        description_text = (
                            (await desc_el.inner_text()).strip() if desc_el else None
                        )

                        criteria_items = await detail_page.query_selector_all(
                            "li.description__job-criteria-item"
                        )
                        criteria: dict[str, str] = {}
                        for item in criteria_items:
                            header_el = await item.query_selector(
                                "h3.description__job-criteria-subheader"
                            )
                            val_el = await item.query_selector(
                                "span.description__job-criteria-text"
                            )
                            if header_el and val_el:
                                key = (await header_el.inner_text()).strip()
                                val = (await val_el.inner_text()).strip()
                                criteria[key] = val

                        raw_payload = {
                            **job,
                            "status_code": status_code,
                            "description": description_text,
                            "description_html": description_html,
                            "criteria": criteria,
                            "raw_html": raw_html,
                        }

                        collected_postings.append(
                            {
                                "source": SOURCE,
                                "source_posting_id": job["source_posting_id"],
                                "url": job["url"],
                                "raw_json": raw_payload,
                            }
                        )

                        await asyncio.sleep(random.uniform(min_delay_seconds, max_delay_seconds))
                    except Exception as exc:
                        print(
                            f"[linkedin] Failed to process job {job['source_posting_id']}: {exc}"
                        )
            finally:
                await parse_context.close()
        finally:
            await browser.close()

    return collected_postings

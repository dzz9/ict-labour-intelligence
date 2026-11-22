import asyncio
import json
import os
import random
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import psycopg
from playwright.async_api import Page, Response, async_playwright

BASE_URL = "https://my.jobstreet.com/ict-jobs/in-Malaysia"
SOURCE = "jobstreet"
DB_DSN = os.getenv(
    "DATABASE_URL",
    "dbname=ict_labour_intelligence user=postgres password=postgres host=localhost port=5432",
)
MAX_PAGES = int(os.getenv("JOBSTREET_MAX_PAGES", "3"))


def normalize_whitespace(text: str | None) -> str | None:
    """Collapse internal whitespace (including non-breaking spaces) and strip."""
    if not text:
        return None
    normalized = " ".join(text.split())
    return normalized or None


def clean_url(url: str) -> str:
    """Resolve relative JobStreet paths and strip tracking query params/fragments."""
    if not url:
        return ""
    absolute = urljoin(BASE_URL, url.strip())
    parsed = urlparse(absolute)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def build_search_page_url(page_number: int) -> str:
    """Build the paginated JobStreet search URL for a 1-based page number."""
    if page_number <= 1:
        return BASE_URL
    parsed = urlparse(BASE_URL)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params["page"] = str(page_number)
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(params), "")
    )


def extract_posting_id(card_job_id: str | None, url: str) -> str | None:
    """Extract JobStreet numeric job ID from card attribute or URL."""
    if card_job_id:
        match = re.search(r"(\d+)", card_job_id)
        if match:
            return match.group(1)
    if url:
        match = re.search(r"/job/(\d+)(?:[/?#]|$)", url)
        if match:
            return match.group(1)
        path = urlparse(url).path.rstrip("/")
        if path:
            return path.split("/")[-1]
    return None


def get_existing_posting_ids(
    conn: psycopg.Connection,
    posting_ids: list[str],
    source: str = SOURCE,
) -> set[str]:
    """Return existing source_posting_id values already stored in raw_postings."""
    unique_ids = list(set(posting_ids))
    if not unique_ids:
        return set()
    query = """
        SELECT DISTINCT source_posting_id
        FROM raw_postings
        WHERE source = %s
          AND source_posting_id = ANY(%s);
    """
    with conn.cursor() as cur:
        cur.execute(query, (source, unique_ids))
        return {row[0] for row in cur.fetchall()}


def insert_posting(
    conn: psycopg.Connection,
    source_posting_id: str,
    url: str,
    raw_payload: dict,
) -> None:
    """Insert a scraped job posting into the raw_postings table."""
    query = """
        INSERT INTO raw_postings (
            raw_posting_id,
            source,
            source_posting_id,
            url,
            scraped_at,
            raw_json,
            processed
        )
        VALUES (
            DEFAULT,
            %s,
            %s,
            %s,
            DEFAULT,
            %s::jsonb,
            FALSE
        )
        ON CONFLICT DO NOTHING;
    """
    with conn.cursor() as cur:
        cur.execute(
            query,
            (
                SOURCE,
                source_posting_id,
                url,
                json.dumps(raw_payload),
            ),
        )
    conn.commit()


async def navigate_with_retry(
    page: Page,
    url: str | None = None,
    max_retries: int = 3,
) -> Response:
    """Navigate to url (or reload current page if url is None) with 403/429/5xx backoff."""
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

        retryable = last_status in (403, 429) or (
            last_status is not None and 500 <= last_status < 600
        )
        if retryable and attempt < max_retries:
            retry_after = response.headers.get("retry-after") if response else None
            if retry_after and retry_after.isdigit():
                delay = min(int(retry_after), 60) + random.uniform(0.5, 1.5)
            else:
                delay = (5 * (2**attempt)) + random.uniform(0.5, 1.5)
            await asyncio.sleep(delay)
            continue

        raise RuntimeError(f"Failed loading {url or page.url}: HTTP {last_status}")

    raise RuntimeError(
        f"Exhausted retries loading {url or page.url}: HTTP {last_status}"
    )


async def ensure_english_search_page(page: Page, url: str) -> Response:
    """Load a JobStreet search page and verify it is served in English."""
    response = await navigate_with_retry(page, url)
    html_lang = (await page.get_attribute("html", "lang") or "").strip().lower()
    if html_lang and not html_lang.startswith("en"):
        raise RuntimeError(
            f"Expected English response page for en-MY locale, got html[lang]={html_lang!r}"
        )
    return response


async def extract_search_cards(page: Page) -> list[dict]:
    """Parse job cards from the current JobStreet search results page."""
    cards = await page.query_selector_all("article[data-job-id]")
    parsed_jobs: list[dict] = []

    for card in cards:
        card_job_id = await card.get_attribute("data-job-id")

        link_el = await card.query_selector(
            'a[data-automation="jobTitle"], a[data-automation="job-list-view-job-link"]'
        )
        raw_href = await link_el.get_attribute("href") if link_el else ""
        cleaned_href = clean_url(raw_href) if raw_href else ""

        posting_id = extract_posting_id(card_job_id, cleaned_href)
        if not posting_id:
            continue
        if not cleaned_href:
            cleaned_href = clean_url(f"/job/{posting_id}")

        title_el = await card.query_selector('[data-automation="jobTitle"]')
        company_el = await card.query_selector('[data-automation="jobCompany"]')
        location_el = await card.query_selector(
            '[data-automation="jobCardLocation"], [data-automation="jobLocation"]'
        )
        salary_el = await card.query_selector('[data-automation="jobSalary"]')
        classification_el = await card.query_selector(
            '[data-automation="jobClassification"]'
        )
        subclassification_el = await card.query_selector(
            '[data-automation="jobSubClassification"]'
        )
        teaser_el = await card.query_selector('[data-automation="jobShortDescription"]')
        date_el = await card.query_selector('[data-automation="jobListingDate"]')

        title = normalize_whitespace(await title_el.inner_text()) if title_el else None
        company = (
            normalize_whitespace(await company_el.inner_text()) if company_el else None
        )
        location = (
            normalize_whitespace(await location_el.inner_text())
            if location_el
            else None
        )
        salary = (
            normalize_whitespace(await salary_el.inner_text()) if salary_el else None
        )
        raw_classification = (
            normalize_whitespace(await classification_el.inner_text())
            if classification_el
            else None
        )
        classification = (
            raw_classification.strip("() ") if raw_classification else None
        )
        subclassification = (
            normalize_whitespace(await subclassification_el.inner_text())
            if subclassification_el
            else None
        )
        teaser = (
            normalize_whitespace(await teaser_el.inner_text()) if teaser_el else None
        )
        raw_listed = (await date_el.inner_text()).strip() if date_el else None
        listed_text = (
            normalize_whitespace(raw_listed.split("•")[0]) if raw_listed else None
        )

        parsed_jobs.append(
            {
                "source_posting_id": posting_id,
                "url": cleaned_href,
                "title": title,
                "company": company,
                "location": location,
                "salary": salary,
                "classification": classification,
                "subclassification": subclassification,
                "teaser": teaser,
                "listed_at": None,
                "listed_text": listed_text,
            }
        )

    return parsed_jobs


async def extract_apollo_job_details(page: Page) -> dict:
    """Extract structured job metadata from window.SEEK_APOLLO_DATA if present."""
    return await page.evaluate(
        """() => {
            const firstByPrefix = (obj, prefix) => {
                if (!obj || typeof obj !== 'object') return null;
                for (const [k, v] of Object.entries(obj)) {
                    if (k === prefix || k.startsWith(prefix + '(') || k.startsWith(prefix + ':')) return v;
                }
                return null;
            };

            const rootQuery = (window.SEEK_APOLLO_DATA || {}).ROOT_QUERY;
            if (!rootQuery) return {};

            const detailsEntry = firstByPrefix(rootQuery, 'jobDetails');
            if (!detailsEntry || !detailsEntry.job) return {};

            const job = detailsEntry.job;
            const advertiser = job.advertiser || {};
            const listedAt = job.listedAt || {};
            const expiresAt = job.expiresAt || {};
            const salary = job.salary || {};
            const workTypes = job.workTypes || {};
            const location = job.location || {};
            const products = job.products || {};
            const questionnaire = products.questionnaire || {};
            const workArrangementsEntry = firstByPrefix(detailsEntry, 'workArrangements') || {};
            const arrangements = Array.isArray(workArrangementsEntry.arrangements)
                ? workArrangementsEntry.arrangements
                    .map((item) => firstByPrefix(item, 'label') || item.type)
                    .filter(Boolean)
                : [];

            const classifications = Array.isArray(job.classifications)
                ? job.classifications
                    .map((item) => firstByPrefix(item, 'label'))
                    .filter(Boolean)
                : [];

            const companyTags = {};
            if (Array.isArray(detailsEntry.companyTags)) {
                for (const tag of detailsEntry.companyTags) {
                    const key = firstByPrefix(tag, 'key');
                    if (key && tag.value) {
                        companyTags[key] = tag.value;
                    }
                }
            }

            const gfjLocationRaw = (detailsEntry.gfjInfo || {}).location || null;
            const gfjLocation = gfjLocationRaw
                ? {
                    country_code: gfjLocationRaw.countryCode || null,
                    country: firstByPrefix(gfjLocationRaw, 'country'),
                    state: firstByPrefix(gfjLocationRaw, 'state'),
                    region: firstByPrefix(gfjLocationRaw, 'region'),
                    suburb: firstByPrefix(gfjLocationRaw, 'suburb'),
                    postcode: gfjLocationRaw.postcode || null,
                }
                : null;

            return {
                title: job.title || null,
                company: firstByPrefix(advertiser, 'name'),
                advertiser: {
                    id: advertiser.id || null,
                    name: firstByPrefix(advertiser, 'name'),
                    is_verified: advertiser.isVerified ?? null,
                    registration_date: (advertiser.registrationDate || {}).dateTimeUtc || null,
                    company_tags: companyTags,
                },
                location: firstByPrefix(location, 'label'),
                gfj_location: gfjLocation,
                salary: salary.label || null,
                work_type: firstByPrefix(workTypes, 'label'),
                work_arrangements: arrangements,
                classifications,
                listed_at: listedAt.dateTimeUtc || null,
                listed_text: firstByPrefix(listedAt, 'label'),
                expires_at: expiresAt.dateTimeUtc || null,
                is_expired: job.isExpired ?? null,
                status: job.status || null,
                teaser: job.abstract || null,
                bullets: Array.isArray(products.bullets) ? products.bullets : [],
                questionnaire: Array.isArray(questionnaire.questions)
                    ? questionnaire.questions
                    : [],
            };
        }"""
    )


async def fetch_job_detail(detail_page: Page, job: dict) -> dict | None:
    """Load a JobStreet job detail page and return the merged raw_payload."""
    response = await navigate_with_retry(detail_page, job["url"])
    status_code = response.status

    try:
        await detail_page.wait_for_selector(
            '[data-automation="jobAdDetails"]', timeout=20000
        )
    except Exception:
        print(
            f"Skipping job {job['source_posting_id']}: "
            f"jobAdDetails not found (url={detail_page.url})"
        )
        return None

    apollo = await extract_apollo_job_details(detail_page)

    title_el = await detail_page.query_selector('[data-automation="job-detail-title"]')
    company_el = await detail_page.query_selector('[data-automation="advertiser-name"]')
    location_el = await detail_page.query_selector(
        '[data-automation="job-detail-location"]'
    )
    classifications_el = await detail_page.query_selector(
        '[data-automation="job-detail-classifications"]'
    )
    work_type_el = await detail_page.query_selector(
        '[data-automation="job-detail-work-type"]'
    )
    salary_el = await detail_page.query_selector(
        '[data-automation="job-detail-salary"]'
    )
    desc_el = await detail_page.query_selector('[data-automation="jobAdDetails"]')
    main_el = await detail_page.query_selector(
        '[data-automation="jobDetailsPage"], main'
    )

    dom_title = normalize_whitespace(await title_el.inner_text()) if title_el else None
    dom_company = (
        normalize_whitespace(await company_el.inner_text()) if company_el else None
    )
    dom_location = (
        normalize_whitespace(await location_el.inner_text()) if location_el else None
    )
    dom_classifications = (
        normalize_whitespace(await classifications_el.inner_text())
        if classifications_el
        else None
    )
    dom_work_type = (
        normalize_whitespace(await work_type_el.inner_text()) if work_type_el else None
    )
    dom_salary = (
        normalize_whitespace(await salary_el.inner_text()) if salary_el else None
    )

    description_html = await desc_el.inner_html() if desc_el else None
    description_text = (await desc_el.inner_text()).strip() if desc_el else None
    raw_html = (
        await main_el.inner_html() if main_el else await detail_page.content()
    )

    title = normalize_whitespace(apollo.get("title")) or dom_title or job.get("title")
    company = (
        normalize_whitespace(apollo.get("company"))
        or dom_company
        or job.get("company")
    )
    location = (
        normalize_whitespace(apollo.get("location"))
        or dom_location
        or job.get("location")
    )
    salary = (
        normalize_whitespace(apollo.get("salary")) or dom_salary or job.get("salary")
    )
    work_type = normalize_whitespace(apollo.get("work_type")) or dom_work_type
    work_arrangements = [
        w
        for w in (
            normalize_whitespace(item) for item in apollo.get("work_arrangements") or []
        )
        if w
    ]
    classifications = [
        c
        for c in (
            normalize_whitespace(item) for item in apollo.get("classifications") or []
        )
        if c
    ]
    if not classifications and dom_classifications:
        classifications = [dom_classifications]

    listed_at = apollo.get("listed_at") or job.get("listed_at")
    listed_text = (
        normalize_whitespace(apollo.get("listed_text")) or job.get("listed_text")
    )
    teaser = normalize_whitespace(apollo.get("teaser")) or job.get("teaser")

    criteria: dict[str, str] = {}
    if work_type:
        criteria["Work type"] = work_type
    if work_arrangements:
        criteria["Work arrangement"] = ", ".join(work_arrangements)
    if classifications:
        criteria["Classification"] = "; ".join(classifications)
    elif job.get("classification"):
        criteria["Classification"] = job["classification"]
    if job.get("subclassification"):
        criteria["Subclassification"] = job["subclassification"]
    if salary:
        criteria["Salary"] = salary

    return {
        **job,
        "title": title,
        "company": company,
        "location": location,
        "salary": salary,
        "work_type": work_type,
        "work_arrangements": work_arrangements,
        "classifications": classifications,
        "teaser": teaser,
        "listed_at": listed_at,
        "listed_text": listed_text,
        "expires_at": apollo.get("expires_at"),
        "is_expired": apollo.get("is_expired"),
        "status": apollo.get("status"),
        "bullets": apollo.get("bullets") or [],
        "questionnaire": apollo.get("questionnaire") or [],
        "advertiser": apollo.get("advertiser"),
        "gfj_location": apollo.get("gfj_location"),
        "status_code": status_code,
        "description": description_text,
        "description_html": description_html,
        "criteria": criteria,
        "raw_html": raw_html,
    }


async def scrape_jobstreet_jobs(max_pages: int = MAX_PAGES) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1366, "height": 768},
                locale="en-MY",
                timezone_id="Asia/Kuala_Lumpur",
                extra_http_headers={
                    "Accept-Language": "en-MY,en-US;q=0.9,en;q=0.8",
                    "Upgrade-Insecure-Requests": "1",
                },
            )
            await context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )

            page = await context.new_page()
            jobs_to_fetch: list[dict] = []
            seen_posting_ids: set[str] = set()

            for page_number in range(1, max_pages + 1):
                search_url = build_search_page_url(page_number)
                await ensure_english_search_page(page, search_url)
                try:
                    await page.wait_for_selector("article[data-job-id]", timeout=30000)
                except Exception:
                    print(f"No job cards found on page {page_number}; stopping pagination.")
                    break

                page_jobs = await extract_search_cards(page)
                for job in page_jobs:
                    posting_id = job["source_posting_id"]
                    if posting_id in seen_posting_ids:
                        continue
                    seen_posting_ids.add(posting_id)
                    jobs_to_fetch.append(job)

                next_page_link = await page.query_selector(
                    f'a[data-automation="page-{page_number + 1}"]'
                )
                if not next_page_link:
                    break

                if page_number < max_pages:
                    await asyncio.sleep(random.uniform(1.5, 2.5))

            with psycopg.connect(DB_DSN) as conn:
                existing_ids = get_existing_posting_ids(
                    conn, [job["source_posting_id"] for job in jobs_to_fetch]
                )
                new_jobs = [
                    job
                    for job in jobs_to_fetch
                    if job["source_posting_id"] not in existing_ids
                ]
                skipped_count = len(jobs_to_fetch) - len(new_jobs)
                print(
                    f"Found {len(jobs_to_fetch)} unique postings; "
                    f"skipping {skipped_count} existing, fetching {len(new_jobs)} new."
                )

                if not new_jobs:
                    return

                detail_page = await context.new_page()

                for job in new_jobs:
                    try:
                        raw_payload = await fetch_job_detail(detail_page, job)
                        if raw_payload is None:
                            await asyncio.sleep(random.uniform(1.5, 2.5))
                            continue

                        insert_posting(
                            conn=conn,
                            source_posting_id=job["source_posting_id"],
                            url=job["url"],
                            raw_payload=raw_payload,
                        )

                        await asyncio.sleep(random.uniform(1.5, 2.5))
                    except Exception as exc:
                        print(
                            f"Failed to process job {job['source_posting_id']}: {exc}"
                        )
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(scrape_jobstreet_jobs())

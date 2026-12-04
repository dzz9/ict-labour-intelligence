from __future__ import annotations

import asyncio
from collections.abc import Collection
from datetime import datetime, timezone
import json
import random
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from playwright.async_api import Page, Response, async_playwright

SOURCE = "maukerja"
DEFAULT_BASE_URL = "https://www.maukerja.my/en/jobsearch/ict-jobs-in-malaysia"
DEFAULT_MAX_PAGES = 3
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def normalize_whitespace(text: str | None) -> str | None:
    """Collapse internal whitespace (including non-breaking spaces) and strip."""
    if not text:
        return None
    normalized = " ".join(str(text).split())
    return normalized or None


def normalize_salary_label(text: str | None) -> str | None:
    """Normalize Maukerja salary strings and omit undisclosed placeholders."""
    normalized = normalize_whitespace(text)
    if not normalized or normalized.lower() in {"undisclosed", "negotiable", "-"}:
        return None
    cleaned = re.sub(r"(?<=\d)\.00\b", "", normalized)
    return cleaned or None


def epoch_ms_to_iso_utc(value: Any) -> str | None:
    """Convert epoch milliseconds/seconds or ISO timestamp into an ISO-8601 UTC string."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if not stripped.isdigit():
            try:
                dt = datetime.fromisoformat(stripped.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                else:
                    dt = dt.astimezone(timezone.utc)
                return dt.isoformat().replace("+00:00", "Z")
            except ValueError:
                return None
        numeric = float(stripped)
    elif isinstance(value, (int, float)):
        numeric = float(value)
    else:
        return None

    if numeric <= 0:
        return None
    seconds = numeric / 1000.0 if numeric >= 1e11 else numeric
    try:
        dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return dt.isoformat().replace("+00:00", "Z")


def align_user_agent_with_browser(user_agent: str, browser_version: str) -> str:
    """Align Chrome version in User-Agent with Chromium's Sec-CH-UA version to avoid 403s."""
    clean_version = (browser_version or "").strip()
    if not clean_version or not user_agent:
        return user_agent
    if "Chrome/" in user_agent:
        return re.sub(r"Chrome/\d+(?:\.\d+)*", f"Chrome/{clean_version}", user_agent)
    return user_agent


def clean_url(url: str, base_url: str = DEFAULT_BASE_URL) -> str:
    """Resolve relative Maukerja paths, preserve /en/ locale prefix, and strip query/fragments."""
    if not url:
        return ""
    absolute = urljoin(base_url, url.strip())
    parsed = urlparse(absolute)
    path = parsed.path
    base_path = urlparse(base_url).path
    if path.startswith("/job/") and base_path.startswith("/en/"):
        path = f"/en{path}"
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def build_search_page_url(page_number: int, base_url: str = DEFAULT_BASE_URL) -> str:
    """Build the paginated Maukerja search URL for a 1-based page number."""
    if page_number <= 1:
        return base_url
    parsed = urlparse(base_url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params["page"] = str(page_number)
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(params), "")
    )


def extract_posting_id(card_job_id: str | None, url: str) -> str | None:
    """Extract Maukerja alphanumeric jobPostID from card attribute or URL."""
    if card_job_id:
        candidate = card_job_id.strip()
        if candidate.startswith("website_search-"):
            candidate = candidate[len("website_search-") :]
        if re.fullmatch(r"[A-Za-z0-9]+", candidate):
            return candidate
    if url:
        match = re.search(r"/(?:[a-z]{2}/)?job/([A-Za-z0-9]+)(?:-|[/?#]|$)", url)
        if match:
            return match.group(1)
        path = urlparse(url).path.rstrip("/")
        if path:
            segment = path.split("/")[-1]
            return segment.split("-")[0] or None
    return None


def _parse_json_attr_labels(raw_attr: str | None) -> list[str]:
    if not raw_attr:
        return []
    try:
        parsed = json.loads(raw_attr)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    labels: list[str] = []
    for item in parsed:
        if isinstance(item, dict):
            label = normalize_whitespace(str(item.get("label") or ""))
        else:
            label = normalize_whitespace(str(item or ""))
        if label:
            labels.append(label)
    return labels


def _clean_skill_bullets(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    cleaned: list[str] = []
    for item in items:
        text = normalize_whitespace(str(item or ""))
        if not text:
            continue
        text = text.lstrip("•·\t ")
        if text:
            cleaned.append(text)
    return cleaned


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

        if response is not None and last_status == 200:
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


async def ensure_english_search_page(
    page: Page,
    url: str,
    max_retries: int = 3,
) -> Response:
    """Load a Maukerja search page and verify it is served in English."""
    response = await navigate_with_retry(page, url, max_retries=max_retries)
    html_lang = (await page.get_attribute("html", "lang") or "").strip().lower()
    if html_lang and not html_lang.startswith("en"):
        raise RuntimeError(
            f"Expected English response page for en-MY locale, got html[lang]={html_lang!r}"
        )
    return response


async def _extract_nuxt_search_jobs_map(page: Page) -> dict[str, dict[str, Any]]:
    """Extract search job entries keyed by jobPostID from window.__NUXT__.state.job.jobs."""
    raw_jobs = await page.evaluate(
        """() => {
            const jobs = (((window.__NUXT__ || {}).state || {}).job || {}).jobs;
            if (!Array.isArray(jobs)) return [];
            return jobs.map((j) => {
                const loc0 = Array.isArray(j.jobLocations) && j.jobLocations.length > 0
                    ? j.jobLocations[0]
                    : null;
                return {
                    job_id: j.jobPostID || null,
                    path: j.path || j.url || null,
                    slug: j.slug || null,
                    title: j.jobTitle || null,
                    company: j.company || null,
                    salary_label: j.salaryLabel || j.salary_label || null,
                    job_types: Array.isArray(j.jobType) ? j.jobType : [],
                    job_category: j.jobCategory || j.job_category || null,
                    work_remotely: j.work_remotely || null,
                    published_date: j.publishedDate || null,
                    created: j.created || null,
                    updated_date: j.updatedDate || null,
                    expired_date: j.expiredDate || j.expiry || null,
                    is_expired: typeof j.expired === 'boolean' ? j.expired : null,
                    city: loc0 ? (loc0.city || loc0.area || null) : (Array.isArray(j.jobCity) ? j.jobCity[0] : null),
                    state: loc0 ? (loc0.state || null) : (Array.isArray(j.jobRegion) ? j.jobRegion[0] : null),
                    country: loc0 ? (loc0.country || null) : (Array.isArray(j.jobCountry) ? j.jobCountry[0] : null),
                    postcode: loc0 ? (loc0.zipcode || null) : null,
                };
            });
        }"""
    )
    mapped: dict[str, dict[str, Any]] = {}
    if isinstance(raw_jobs, list):
        for entry in raw_jobs:
            if isinstance(entry, dict) and entry.get("job_id"):
                mapped[str(entry["job_id"])] = entry
    return mapped


async def extract_search_cards(
    page: Page,
    base_url: str = DEFAULT_BASE_URL,
) -> list[dict[str, Any]]:
    """Parse job cards from the current Maukerja search results page."""
    nuxt_map = await _extract_nuxt_search_jobs_map(page)
    cards = await page.query_selector_all("mkrb-job-card")
    parsed_jobs: list[dict[str, Any]] = []

    if cards:
        for card in cards:
            card_job_id = await card.get_attribute("job-id") or await card.get_attribute("id")
            raw_href = await card.get_attribute("href") or ""
            cleaned_href = clean_url(raw_href, base_url=base_url) if raw_href else ""

            posting_id = extract_posting_id(card_job_id, cleaned_href)
            if not posting_id:
                continue

            nuxt_job = nuxt_map.get(posting_id, {})
            if not cleaned_href:
                fallback_path = nuxt_job.get("path") or f"/en/job/{posting_id}"
                cleaned_href = clean_url(str(fallback_path), base_url=base_url)

            title = normalize_whitespace(await card.get_attribute("job-title")) or normalize_whitespace(
                nuxt_job.get("title")
            )
            company = normalize_whitespace(await card.get_attribute("company")) or normalize_whitespace(
                nuxt_job.get("company")
            )
            location_labels = _parse_json_attr_labels(await card.get_attribute("locations"))
            if not location_labels:
                location_labels = [
                    part
                    for part in (
                        normalize_whitespace(nuxt_job.get("city")),
                        normalize_whitespace(nuxt_job.get("state")),
                    )
                    if part
                ]
            location = ", ".join(dict.fromkeys(location_labels)) if location_labels else None

            salary = normalize_salary_label(
                await card.get_attribute("salary")
            ) or normalize_salary_label(nuxt_job.get("salary_label"))

            job_types = _parse_json_attr_labels(await card.get_attribute("job-types"))
            if not job_types and isinstance(nuxt_job.get("job_types"), list):
                job_types = [
                    t for t in (normalize_whitespace(x) for x in nuxt_job["job_types"]) if t
                ]
            work_type = ", ".join(job_types) if job_types else None

            classification = normalize_whitespace(nuxt_job.get("job_category"))
            teaser = normalize_whitespace(await card.get_attribute("highlight"))
            posted_at_attr = await card.get_attribute("posted-at")
            listed_at = (
                epoch_ms_to_iso_utc(posted_at_attr)
                or epoch_ms_to_iso_utc(nuxt_job.get("created"))
                or epoch_ms_to_iso_utc(nuxt_job.get("published_date"))
            )

            parsed_jobs.append(
                {
                    "source_posting_id": posting_id,
                    "url": cleaned_href,
                    "title": title,
                    "company": company,
                    "location": location,
                    "salary": salary,
                    "work_type": work_type,
                    "classification": classification,
                    "subclassification": None,
                    "teaser": teaser,
                    "listed_at": listed_at,
                    "listed_text": None,
                }
            )
        return parsed_jobs

    for posting_id, nuxt_job in nuxt_map.items():
        fallback_path = nuxt_job.get("path") or f"/en/job/{posting_id}"
        cleaned_href = clean_url(str(fallback_path), base_url=base_url)
        location_parts = [
            part
            for part in (
                normalize_whitespace(nuxt_job.get("city")),
                normalize_whitespace(nuxt_job.get("state")),
            )
            if part
        ]
        job_types = [
            t
            for t in (normalize_whitespace(x) for x in (nuxt_job.get("job_types") or []))
            if t
        ]
        parsed_jobs.append(
            {
                "source_posting_id": posting_id,
                "url": cleaned_href,
                "title": normalize_whitespace(nuxt_job.get("title")),
                "company": normalize_whitespace(nuxt_job.get("company")),
                "location": ", ".join(dict.fromkeys(location_parts)) if location_parts else None,
                "salary": normalize_salary_label(nuxt_job.get("salary_label")),
                "work_type": ", ".join(job_types) if job_types else None,
                "classification": normalize_whitespace(nuxt_job.get("job_category")),
                "subclassification": None,
                "teaser": None,
                "listed_at": epoch_ms_to_iso_utc(nuxt_job.get("created"))
                or epoch_ms_to_iso_utc(nuxt_job.get("published_date")),
                "listed_text": None,
            }
        )

    return parsed_jobs


async def extract_nuxt_job_details(page: Page) -> dict[str, Any]:
    """Extract structured job metadata from window.__NUXT__.state.jobDetail and JSON-LD."""
    return await page.evaluate(
        """() => {
            const jobDetailState = (((window.__NUXT__ || {}).state || {}).jobDetail) || {};
            const jd = jobDetailState.jobDetails || {};

            let ldPosting = null;
            for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
                try {
                    const parsed = JSON.parse(script.textContent || '');
                    if (parsed && parsed['@type'] === 'JobPosting') {
                        ldPosting = parsed;
                        break;
                    }
                } catch (_err) {}
            }

            if (!jd.jobPostID && !ldPosting) {
                return {};
            }

            const loc0 = Array.isArray(jd.jobLocations) && jd.jobLocations.length > 0
                ? jd.jobLocations[0]
                : null;
            const ldAddr = (((ldPosting || {}).jobLocation || {}).address) || {};

            const country = (loc0 && loc0.country)
                || (Array.isArray(jd.jobCountry) && jd.jobCountry[0])
                || null;
            const countryCode = ldAddr.addressCountry
                || (country && country.toLowerCase() === 'malaysia' ? 'MY' : null);
            const state = (loc0 && loc0.state)
                || (Array.isArray(jd.jobRegion) && jd.jobRegion[0])
                || (Array.isArray(jd.region) && jd.region[0])
                || ldAddr.addressRegion
                || null;
            const suburb = (loc0 && (loc0.city || loc0.area))
                || (Array.isArray(jd.jobCity) && jd.jobCity[0])
                || ldAddr.addressLocality
                || null;
            const postcode = (loc0 && loc0.zipcode) || ldAddr.postalCode || null;

            const gfjLocation = (country || countryCode || state || suburb || postcode)
                ? {
                    country_code: countryCode,
                    country: country,
                    state: state,
                    region: state,
                    suburb: suburb,
                    postcode: postcode,
                }
                : null;

            const workArrangements = [];
            if (typeof jd.work_remotely === 'string' && jd.work_remotely.toLowerCase() === 'yes') {
                workArrangements.push('Remote');
            } else if (jd.work_remotely === true) {
                workArrangements.push('Remote');
            }

            const classifications = [];
            const cat = jd.jobCategory || jd.job_category || (ldPosting && ldPosting.occupationalCategory);
            if (cat) {
                classifications.push(cat);
            }

            const companyName = jd.company
                || (((ldPosting || {}).hiringOrganization || {}).name)
                || null;

            return {
                title: jd.jobTitle || (ldPosting && ldPosting.title) || null,
                company: companyName,
                advertiser: companyName
                    ? {
                        id: jd.company_id || null,
                        name: companyName,
                        slug: jd.company_slug || null,
                        is_verified: jd.companyVerified ?? null,
                    }
                    : null,
                location_parts: [suburb, state].filter(Boolean),
                gfj_location: gfjLocation,
                salary_label: jd.salaryLabel || jd.salary_label || null,
                lower_monthly_salary: jd.lowerMonthlySalary ?? jd.lowerSalary ?? null,
                upper_monthly_salary: jd.upperMonthlySalary ?? jd.upperSalary ?? null,
                work_types: Array.isArray(jd.jobType) ? jd.jobType : [],
                work_arrangements: workArrangements,
                classifications: classifications,
                minimum_education: jd.minimumEducation || null,
                published_date: (ldPosting && ldPosting.datePosted) || jd.created || jd.publishedDate || null,
                expires_at: (ldPosting && ldPosting.validThrough) || jd.expiredDate || jd.expiry || null,
                is_expired: typeof jd.expired === 'boolean' ? jd.expired : null,
                status: jd.expired === true ? 'EXPIRED' : 'ACTIVE',
                required_skills: Array.isArray(jd.requiredSkills)
                    ? jd.requiredSkills
                    : (ldPosting && Array.isArray(ldPosting.skills) ? ldPosting.skills : []),
                requirement_html: jd.requirement || null,
                responsibility_html: jd.responsibility || null,
                benefits_html: jd.benefits || null,
                job_description_html: jd.jobDescription || null,
                ld_description: (ldPosting && ldPosting.description) || null,
            };
        }"""
    )


def _assemble_fallback_description_html(nuxt: dict[str, Any]) -> str | None:
    sections: list[str] = []
    if nuxt.get("job_description_html"):
        sections.append(str(nuxt["job_description_html"]))
    if nuxt.get("requirement_html"):
        sections.append(f"<h3>Requirements</h3>\n{nuxt['requirement_html']}")
    if nuxt.get("responsibility_html"):
        sections.append(f"<h3>Responsibilities</h3>\n{nuxt['responsibility_html']}")
    if nuxt.get("benefits_html"):
        sections.append(f"<h3>Benefits</h3>\n{nuxt['benefits_html']}")
    if sections:
        return "\n".join(sections)
    if nuxt.get("ld_description"):
        return str(nuxt["ld_description"])
    return None


async def fetch_job_detail(
    detail_page: Page,
    job: dict[str, Any],
    max_retries: int = 3,
) -> dict[str, Any] | None:
    """Load a Maukerja job detail page and return the merged raw_payload."""
    response = await navigate_with_retry(detail_page, job["url"], max_retries=max_retries)
    status_code = response.status

    try:
        await detail_page.wait_for_selector(
            ".job-description-content, #job-description, .job-info",
            timeout=20000,
        )
    except Exception:
        pass

    nuxt = await extract_nuxt_job_details(detail_page)

    title_el = await detail_page.query_selector(".job-info h2.font-bold")
    company_el = await detail_page.query_selector('.job-info a[href*="/company/"]')
    location_el = await detail_page.query_selector(".job-info .job-location")
    salary_el = await detail_page.query_selector(".job-info .view-salary-passthrough")
    desc_el = await detail_page.query_selector(
        ".job-description-content, #job-description"
    )
    info_el = await detail_page.query_selector(".job-info")

    if not desc_el and not nuxt.get("title"):
        print(
            f"[maukerja] Skipping job {job['source_posting_id']}: "
            f"job details not found (url={detail_page.url})"
        )
        return None

    dom_title = normalize_whitespace(await title_el.inner_text()) if title_el else None
    dom_company = (
        normalize_whitespace(await company_el.inner_text()) if company_el else None
    )
    dom_location = (
        normalize_whitespace(await location_el.inner_text()) if location_el else None
    )
    dom_salary = (
        normalize_salary_label(await salary_el.inner_text()) if salary_el else None
    )

    description_html = (
        await desc_el.inner_html()
        if desc_el
        else _assemble_fallback_description_html(nuxt)
    )
    description_text = (
        (await desc_el.inner_text()).strip()
        if desc_el
        else normalize_whitespace(nuxt.get("ld_description"))
    )
    raw_html = (
        await info_el.inner_html() if info_el else await detail_page.content()
    )

    title = normalize_whitespace(nuxt.get("title")) or dom_title or job.get("title")
    company = (
        normalize_whitespace(nuxt.get("company"))
        or dom_company
        or job.get("company")
    )

    nuxt_loc_parts = [
        p for p in (normalize_whitespace(x) for x in (nuxt.get("location_parts") or [])) if p
    ]
    nuxt_location = ", ".join(dict.fromkeys(nuxt_loc_parts)) if nuxt_loc_parts else None
    location = dom_location or nuxt_location or job.get("location")

    salary = (
        dom_salary
        or normalize_salary_label(nuxt.get("salary_label"))
        or job.get("salary")
    )
    if not salary:
        low_sal = nuxt.get("lower_monthly_salary")
        high_sal = nuxt.get("upper_monthly_salary")
        if isinstance(low_sal, (int, float)) and isinstance(high_sal, (int, float)) and low_sal > 0 and high_sal > 0:
            salary = f"RM{int(low_sal):,} - RM{int(high_sal):,} Per Month"

    nuxt_work_types = [
        wt for wt in (normalize_whitespace(x) for x in (nuxt.get("work_types") or [])) if wt
    ]
    work_type = ", ".join(nuxt_work_types) if nuxt_work_types else job.get("work_type")

    work_arrangements = [
        w
        for w in (
            normalize_whitespace(item) for item in (nuxt.get("work_arrangements") or [])
        )
        if w
    ]
    classifications = [
        c
        for c in (
            normalize_whitespace(item) for item in (nuxt.get("classifications") or [])
        )
        if c
    ]
    if not classifications and job.get("classification"):
        classifications = [job["classification"]]

    listed_at = epoch_ms_to_iso_utc(nuxt.get("published_date")) or job.get("listed_at")
    expires_at = epoch_ms_to_iso_utc(nuxt.get("expires_at"))
    bullets = _clean_skill_bullets(nuxt.get("required_skills"))
    minimum_education = normalize_whitespace(nuxt.get("minimum_education"))

    criteria: dict[str, str] = {}
    if work_type:
        criteria["Work type"] = work_type
    if work_arrangements:
        criteria["Work arrangement"] = ", ".join(work_arrangements)
    if classifications:
        criteria["Classification"] = "; ".join(classifications)
    if salary:
        criteria["Salary"] = salary
    if location:
        criteria["Location"] = location
    if minimum_education:
        criteria["Minimum education"] = minimum_education

    return {
        **job,
        "title": title,
        "company": company,
        "location": location,
        "salary": salary,
        "work_type": work_type,
        "work_arrangements": work_arrangements,
        "classifications": classifications,
        "teaser": job.get("teaser"),
        "listed_at": listed_at,
        "listed_text": job.get("listed_text"),
        "expires_at": expires_at,
        "is_expired": nuxt.get("is_expired"),
        "status": nuxt.get("status"),
        "bullets": bullets,
        "minimum_education": minimum_education,
        "advertiser": nuxt.get("advertiser"),
        "gfj_location": nuxt.get("gfj_location"),
        "status_code": status_code,
        "description": description_text,
        "description_html": description_html,
        "criteria": criteria,
        "raw_html": raw_html,
    }


async def scrape_maukerja_jobs(
    existing_posting_ids: Collection[str] | None = None,
    *,
    base_url: str = DEFAULT_BASE_URL,
    max_pages: int = DEFAULT_MAX_PAGES,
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
    """Scrape Maukerja ICT postings and return collected posting records."""
    existing_ids = set(existing_posting_ids or ())
    collected_postings: list[dict[str, Any]] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            effective_user_agent = align_user_agent_with_browser(
                user_agent, browser.version
            )
            context = await browser.new_context(
                user_agent=effective_user_agent,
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
            jobs_to_fetch: list[dict[str, Any]] = []
            seen_posting_ids: set[str] = set()

            for page_number in range(1, max_pages + 1):
                search_url = build_search_page_url(page_number, base_url=base_url)
                await ensure_english_search_page(page, search_url, max_retries=max_retries)
                try:
                    await page.wait_for_selector("mkrb-job-card", timeout=30000)
                except Exception:
                    fallback_jobs = await _extract_nuxt_search_jobs_map(page)
                    if not fallback_jobs:
                        print(
                            f"[maukerja] No job cards found on page {page_number}; stopping pagination."
                        )
                        break

                page_jobs = await extract_search_cards(page, base_url=base_url)
                if not page_jobs:
                    print(
                        f"[maukerja] No job cards found on page {page_number}; stopping pagination."
                    )
                    break

                for job in page_jobs:
                    posting_id = job["source_posting_id"]
                    if posting_id in seen_posting_ids:
                        continue
                    seen_posting_ids.add(posting_id)
                    jobs_to_fetch.append(job)

                next_page_link = await page.query_selector(
                    f'a.pagination-next[href], a.pagination-link[href*="page={page_number + 1}"]'
                )
                if not next_page_link:
                    break

                if page_number < max_pages:
                    await asyncio.sleep(
                        random.uniform(min_delay_seconds, max_delay_seconds)
                    )

            new_jobs = [
                job
                for job in jobs_to_fetch
                if job["source_posting_id"] not in existing_ids
            ]
            skipped_count = len(jobs_to_fetch) - len(new_jobs)
            print(
                f"[maukerja] Found {len(jobs_to_fetch)} unique postings; "
                f"skipping {skipped_count} existing, fetching {len(new_jobs)} new."
            )

            if not new_jobs:
                return []

            detail_page = await context.new_page()

            for job in new_jobs:
                try:
                    raw_payload = await fetch_job_detail(
                        detail_page, job, max_retries=max_retries
                    )
                    if raw_payload is None:
                        await asyncio.sleep(
                            random.uniform(min_delay_seconds, max_delay_seconds)
                        )
                        continue

                    collected_postings.append(
                        {
                            "source": SOURCE,
                            "source_posting_id": job["source_posting_id"],
                            "url": job["url"],
                            "raw_json": raw_payload,
                        }
                    )

                    await asyncio.sleep(
                        random.uniform(min_delay_seconds, max_delay_seconds)
                    )
                except Exception as exc:
                    print(
                        f"[maukerja] Failed to process job {job['source_posting_id']}: {exc}"
                    )
        finally:
            await browser.close()

    return collected_postings

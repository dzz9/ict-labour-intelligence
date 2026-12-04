from __future__ import annotations

import html
import re
from typing import Any

from processing.whitespace import normalize_whitespace

_COMPANY_HTML_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'<a[^>]*class="[^"]*topcard__org-name-link[^"]*"[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r'<span[^>]*class="topcard__flavor"[^>]*>(.*?)</span>',
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"Join to apply for the\s+<strong>.*?</strong>\s+role at\s+<strong>(.*?)</strong>",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r'<([a-z0-9]+)[^>]*data-automation="advertiser-name"[^>]*>(.*?)</\1>',
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r'<([a-z0-9]+)[^>]*data-automation="jobCompany"[^>]*>(.*?)</\1>',
        re.IGNORECASE | re.DOTALL,
    ),
)


def normalize_company_name(company: str | None) -> str:
    """Clean HTML entities, encoding artifacts, and spacing noise from a company title."""
    if not company:
        return ""

    text = re.sub(r"<[^>]+>", " ", str(company))
    text = html.unescape(text)
    text = re.sub(r"[\ufffd\u200b-\u200f\ufeff®™©]", "", text)
    text = normalize_whitespace(text)
    if not text:
        return ""

    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\[\s+", "[", text)
    text = re.sub(r"\s+\]", "]", text)
    text = re.sub(r"\b([Ss][Dd][Nn])\.([Bb][Hh][Dd])\b", r"\1. \2", text)
    text = re.sub(r"\b([Pp][Tt][Ee])\.([Ll][Tt][Dd])\b", r"\1. \2", text)
    text = normalize_whitespace(text).strip(" ,|•·:;/-–—")
    return text[:200].rstrip()


def extract_company_name(payload: dict[str, Any]) -> str:
    """Extract and clean company title from portal payload fields or HTML fallbacks."""
    advertiser = payload.get("advertiser")
    advertiser_name = (
        advertiser.get("name")
        if isinstance(advertiser, dict)
        else advertiser
        if isinstance(advertiser, str)
        else None
    )

    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    criteria_company = None
    for key, val in criteria.items():
        if (
            isinstance(key, str)
            and key.strip().lower() in {"company", "company name", "employer", "advertiser"}
            and val
        ):
            criteria_company = str(val)
            break

    for candidate in (
        payload.get("company"),
        payload.get("company_name"),
        advertiser_name,
        criteria_company,
    ):
        if isinstance(candidate, str):
            cleaned = normalize_company_name(candidate)
            if cleaned:
                return cleaned

    raw_html = payload.get("raw_html")
    if isinstance(raw_html, str) and raw_html:
        for pattern in _COMPANY_HTML_PATTERNS:
            match = pattern.search(raw_html)
            if match:
                inner = match.group(match.lastindex or 1)
                cleaned = normalize_company_name(inner)
                if cleaned:
                    return cleaned

    return "Unknown"

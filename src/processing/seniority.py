from __future__ import annotations

import re
from typing import Any

from processing.whitespace import normalize_whitespace

_SENIORITY_TITLE_RULES: tuple[tuple[str, str], ...] = (
    ("Intern", r"\b(?:intern|internship|trainee|apprentice|protege|protégé)\b"),
    ("Executive", r"\b(?:cto|cio|ciso|vp|vice\s+president|chief\s+\w+\s+officer|director|head\s+of)\b"),
    ("Manager", r"\b(?:manager|mgr)\b"),
    ("Lead", r"\b(?:lead|principal|staff\s+engineer|architect|tech\s+lead|team\s+lead)\b"),
    ("Senior", r"\b(?:senior|sr\.?|specialist|expert)\b"),
    ("Junior", r"\b(?:junior|jr\.?|entry[- ]level|fresh\s+grad(?:uate)?|graduate|associate)\b"),
    ("Mid", r"\b(?:mid[- ]?level|intermediate|executive)\b"),
)

_EXPERIENCE_YEARS_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|to|-|–)?\s*(?:\d{1,2})?\s*years?\s+(?:of\s+)?experience\b",
    re.IGNORECASE,
)


def normalize_seniority_level(
    title: str | None,
    payload: dict[str, Any],
    clean_text: str,
) -> str:
    """Normalize seniority level to standard buckets (Intern, Junior, Mid, Senior, Lead, Manager, Executive)."""
    clean_title = normalize_whitespace(title)

    for level, pattern in _SENIORITY_TITLE_RULES:
        if clean_title and re.search(pattern, clean_title, re.IGNORECASE):
            return level[:30]

    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    raw_seniority = normalize_whitespace(str(criteria.get("Seniority level") or ""))
    if raw_seniority:
        lower = raw_seniority.lower()
        if "intern" in lower:
            return "Intern"
        if "entry" in lower or "associate" in lower:
            return "Junior"
        if "mid-senior" in lower or "mid" in lower:
            return "Mid"
        if "director" in lower or "executive" in lower:
            return "Executive"

    # Fallback: infer from years of experience mentioned in description
    exp_match = _EXPERIENCE_YEARS_RE.search(clean_text)
    if exp_match:
        years = int(exp_match.group(1))
        if years <= 2:
            return "Junior"
        if years <= 4:
            return "Mid"
        return "Senior"

    return "Mid"

from __future__ import annotations

from datetime import date, datetime, timedelta
import re
from typing import Any

from processing.whitespace import normalize_whitespace

_RECENT_HOURS_MINUTES_RE = re.compile(r"\b\d+\s*[hm]\s*ago\b")
_RELATIVE_POSTED_RE = re.compile(
    r"(\d+)\+?\s*(d|day|days|w|wk|week|weeks|mo|mth|month|months)"
)


def parse_posted_date(
    payload: dict[str, Any],
    collected_date: date,
) -> date | None:
    """Parse posted_date from ISO listed_at or relative listed_text."""
    listed_at = payload.get("listed_at")
    if isinstance(listed_at, str) and listed_at.strip():
        iso_val = listed_at.strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(iso_val).date()
        except ValueError:
            pass

    listed_text = normalize_whitespace(str(payload.get("listed_text") or "")).lower()
    if not listed_text:
        return None

    if any(tok in listed_text for tok in ("just now", "today", "hour", "minute", "second")) or _RECENT_HOURS_MINUTES_RE.search(
        listed_text
    ):
        return collected_date
    if "yesterday" in listed_text:
        return collected_date - timedelta(days=1)

    rel_match = _RELATIVE_POSTED_RE.search(listed_text)
    if rel_match:
        amount = int(rel_match.group(1))
        unit = rel_match.group(2)
        if unit.startswith("d"):
            return collected_date - timedelta(days=amount)
        if unit.startswith("w"):
            return collected_date - timedelta(weeks=amount)
        if unit.startswith("m"):
            return collected_date - timedelta(days=amount * 30)

    return None

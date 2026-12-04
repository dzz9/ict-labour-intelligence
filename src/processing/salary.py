from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any

_SALARY_RANGE_RE = re.compile(
    r"(?:RM|MYR|\$)\s*"
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*"
    r"(?:-|–|—|to)\s*"
    r"(?:RM|MYR|\$)?\s*"
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?"
    r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
    re.IGNORECASE,
)

_SALARY_SINGLE_RE = re.compile(
    r"(up\s+to|from|starting\s+from|min(?:imum)?|max(?:imum)?)?\s*"
    r"(?:RM|MYR)\s*"
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*(\+)?"
    r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
    re.IGNORECASE,
)


def _parse_salary_number(raw_num: str, has_k_suffix: bool) -> Decimal | None:
    cleaned = raw_num.replace(",", "").strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if has_k_suffix:
        value *= Decimal("1000")
    return value


def _normalize_salary_period(amount: Decimal, period_hint: str) -> Decimal:
    hint = period_hint.lower()
    if any(tok in hint for tok in ("year", "yr", "annum", "annual", "p.a", "/a")):
        amount = amount / Decimal("12")
    elif any(tok in hint for tok in ("hour", "/hr", "hr")):
        amount = amount * Decimal("160")
    elif any(tok in hint for tok in ("day", "/d", "daily")):
        amount = amount * Decimal("22")
    elif any(tok in hint for tok in ("week", "/wk")):
        amount = amount * Decimal("4.33")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def extract_salary_range(
    payload: dict[str, Any],
    clean_text: str,
) -> tuple[Decimal | None, Decimal | None]:
    """Extract normalized monthly (salary_min, salary_max) from salary fields or description."""
    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    candidates = [
        payload.get("salary"),
        criteria.get("Salary"),
        clean_text,
    ]

    for candidate in candidates:
        if not candidate:
            continue
        text = str(candidate)

        match = _SALARY_RANGE_RE.search(text)
        if match:
            low = _parse_salary_number(match.group(1), bool(match.group(2)))
            high = _parse_salary_number(match.group(3), bool(match.group(4)))
            period = match.group(5) or ""
            if low is not None and high is not None:
                low = _normalize_salary_period(low, period)
                high = _normalize_salary_period(high, period)
                if low > high:
                    low, high = high, low
                if Decimal("500") <= low <= Decimal("200000") and high <= Decimal("300000"):
                    return low, high

        single = _SALARY_SINGLE_RE.search(text)
        if single:
            qualifier = (single.group(1) or "").lower()
            val = _parse_salary_number(single.group(2), bool(single.group(3)))
            plus = bool(single.group(4))
            period = single.group(5) or ""
            if val is not None:
                val = _normalize_salary_period(val, period)
                if Decimal("500") <= val <= Decimal("200000"):
                    if "up to" in qualifier or "max" in qualifier:
                        return None, val
                    if "from" in qualifier or "min" in qualifier or plus:
                        return val, None
                    return val, val

    return None, None

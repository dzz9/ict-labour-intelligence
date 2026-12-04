from __future__ import annotations

from typing import Any

from processing.whitespace import normalize_whitespace


def normalize_employment_type(
    title: str | None,
    payload: dict[str, Any],
) -> str:
    """Normalize employment type (Full-time, Part-time, Contract, Internship, Temporary, Freelance)."""
    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    raw_values = [
        payload.get("work_type"),
        criteria.get("Employment type"),
        criteria.get("Work type"),
        title,
    ]
    combined = normalize_whitespace(" ".join(str(v) for v in raw_values if v)).lower()

    if any(k in combined for k in ("intern", "trainee", "industrial training")):
        return "Internship"
    if "contract" in combined or "fixed term" in combined or "fixed-term" in combined:
        return "Contract"
    if "part-time" in combined or "part time" in combined:
        return "Part-time"
    if "temporary" in combined or "temp" in combined or "casual" in combined:
        return "Temporary"
    if "freelance" in combined or "gig" in combined:
        return "Freelance"
    if "full-time" in combined or "full time" in combined or "permanent" in combined:
        return "Full-time"
    return "Full-time"

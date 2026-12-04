from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def determine_is_active(payload: dict[str, Any], scraped_at: datetime | None) -> bool:
    """Determine whether the job posting was active at collection time."""
    if payload.get("is_expired") is True:
        return False

    status = str(payload.get("status") or "").strip().upper()
    if status in {"EXPIRED", "CLOSED", "INACTIVE", "REMOVED"}:
        return False

    expires_at = payload.get("expires_at")
    if isinstance(expires_at, str) and expires_at.strip():
        try:
            exp_dt = datetime.fromisoformat(expires_at.strip().replace("Z", "+00:00"))
            ref_dt = scraped_at or datetime.now(timezone.utc)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=timezone.utc)
            if exp_dt < ref_dt:
                return False
        except ValueError:
            pass

    return True

from __future__ import annotations


def normalize_whitespace(text: str | None) -> str:
    """Collapse internal whitespace and strip leading/trailing spaces."""
    if not text:
        return ""
    return " ".join(text.split())

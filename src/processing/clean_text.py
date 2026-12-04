from __future__ import annotations

import html
import re
from typing import Any

from processing.whitespace import normalize_whitespace

BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)show\s+(?:more|less)"),
    re.compile(r"(?i)apply\s+(?:now|on\s+company\s+site)"),
    re.compile(r"(?i)report\s+this\s+job(?:\s+advert)?"),
    re.compile(r"(?i)your\s+application\s+will\s+include\s+the\s+following\s+questions:?.*$", re.DOTALL),
    re.compile(r"(?i)be\s+careful\s+don'?t\s+provide\s+your\s+bank\s+or\s+credit\s+card\s+details.*$", re.DOTALL),
)


def strip_html(raw_text: str | None) -> str:
    """Remove HTML tags, scripts/styles, and portal boilerplate from text."""
    if not raw_text:
        return ""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_text)
    text = re.sub(r"(?i)<\s*(?:br|/p|/div|/li|/h[1-6]|tr)\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    for pattern in BOILERPLATE_PATTERNS:
        text = pattern.sub(" ", text)
    lines = [normalize_whitespace(line) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def build_clean_document_text(payload: dict[str, Any]) -> str:
    """Assemble a clean, boilerplate-free text corpus for skill & attribute extraction."""
    sections: list[str] = []

    title = normalize_whitespace(payload.get("title"))
    if title:
        sections.append(title)

    teaser = strip_html(payload.get("teaser"))
    if teaser:
        sections.append(teaser)

    bullets = payload.get("bullets")
    if isinstance(bullets, list):
        clean_bullets = [strip_html(str(b)) for b in bullets if b]
        if clean_bullets:
            sections.append("\n".join(clean_bullets))

    description = payload.get("description")
    if description:
        sections.append(strip_html(str(description)))
    elif payload.get("description_html"):
        sections.append(strip_html(str(payload["description_html"])))
    elif payload.get("raw_html"):
        sections.append(strip_html(str(payload["raw_html"])))

    return "\n".join(section for section in sections if section)

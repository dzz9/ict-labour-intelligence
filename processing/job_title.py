from __future__ import annotations

import html
import re

from processing.location import CITY_ALIASES, CITY_TO_STATE, STATE_ALIASES
from processing.whitespace import normalize_whitespace

# Extra regional, country, and Malaysian locality terms stripped from job titles
TITLE_EXTRA_LOCATIONS: frozenset[str] = frozenset(
    {
        "malaysia",
        "msia",
        "m'sia",
        "west malaysia",
        "east malaysia",
        "peninsular malaysia",
        "nationwide",
        "all states",
        "asia",
        "apac",
        "asia pacific",
        "asia-pacific",
        "sea",
        "s.e.a",
        "s.e.a.",
        "southeast asia",
        "south east asia",
        "asean",
        "emea",
        "singapore",
        "sg",
        "indonesia",
        "thailand",
        "vietnam",
        "philippines",
        "india",
        "china",
        "hong kong",
        "hk",
        "taiwan",
        "japan",
        "korea",
        "south korea",
        "australia",
        "brunei",
        "myanmar",
        "cambodia",
        "laos",
        "greater kuala lumpur",
        "greater kl",
        "greater johor bahru",
        "greater jb",
        "greater penang",
        "johore",
        "johor baharu",
        "penang island",
        "mainland penang",
        "kv",
        "subang",
        "damansara perdana",
        "damansara utama",
        "damansara jaya",
        "ttdi",
        "taman tun dr ismail",
        "desaparkcity",
        "desa parkcity",
        "tropicana",
        "sri petaling",
        "old klang road",
        "jalan ipoh",
        "klia",
        "sendayan",
        "senawang",
        "gelugor",
        "tanjung tokong",
        "simpang ampat",
        "kulim hi-tech",
        "kulim hi-tech park",
        "gelang patah",
        "tebrau",
        "plentong",
        "mount austin",
        "medini",
        "pengerang",
        "gebeng",
        "kk",
        "langkawi",
        "sungai besi",
        "setiawangsa",
        "bandar botanic",
        "bukit tinggi",
        "kota kemuning",
        "bukit jelutong",
        "putra heights",
        "balakong",
        "semenyih",
        "kl eco city",
        "trx",
        "tun razak exchange",
        "midvalley",
        "klang valley",
        "lembah klang",
        "northern region",
        "southern region",
        "central region",
        "east coast region",
        "w.p.",
        "wp",
        "wilayah persekutuan",
        "federal territory",
    }
)

TITLE_LOCATION_TERMS: frozenset[str] = frozenset(
    (set(STATE_ALIASES) | set(CITY_ALIASES) | set(CITY_TO_STATE) | set(TITLE_EXTRA_LOCATIONS))
    - {"remote"}
)

TITLE_WORK_ARRANGEMENT_TERMS: frozenset[str] = frozenset(
    {
        "remote",
        "fully remote",
        "100% remote",
        "remote working",
        "remote work",
        "hybrid",
        "hybrid working",
        "hybrid work",
        "hybrid arrangement",
        "wfh",
        "work from home",
        "working from home",
        "home-based",
        "home based",
        "on-site",
        "onsite",
        "on site",
        "wfo",
        "work from office",
    }
)

TITLE_URGENCY_TERMS: frozenset[str] = frozenset(
    {
        "urgent",
        "urgently",
        "asap",
        "immediate",
        "hiring",
        "hot job",
        "hot",
        "new",
        "urgent!",
        "hiring!",
        "asap!",
    }
)

TITLE_ROLE_HINT_WORDS: frozenset[str] = frozenset(
    {
        "engineer",
        "developer",
        "manager",
        "director",
        "analyst",
        "specialist",
        "architect",
        "technician",
        "consultant",
        "lead",
        "leader",
        "officer",
        "executive",
        "administrator",
        "admin",
        "coordinator",
        "supervisor",
        "support",
        "designer",
        "scientist",
        "tester",
        "programmer",
        "operator",
        "head",
        "chief",
        "cto",
        "cio",
        "ciso",
        "svp",
        "vp",
        "intern",
        "trainee",
        "teacher",
        "instructor",
        "lecturer",
        "associate",
        "assistant",
        "staff",
    }
)

TITLE_PRESERVED_ACRONYMS: frozenset[str] = frozenset(
    {
        "IT", "ICT", "AI", "ML", "NLP", "LLM", "SAP", "ERP", "CRM", "BI", "ETL", "DBA",
        "SQL", "NOSQL", "AWS", "GCP", "API", "SDK", "CI", "CD", "QA", "QC", "SDET",
        "UI", "UX", "SRE", "SOC", "NOC", "GRC", "IAM", "PAM", "SIEM", "VAPT",
        "CISO", "CTO", "CIO", "CEO", "CFO", "COO", "VP", "SVP", "EVP", "AVP", "GM", "MD",
        "AM", "PM", "BA", "SA", "HR", "HRIS", "ITSM", "ITIL", "ELV", "BMS", "CCTV", "OT",
        "IOT", "DC", "IDC", "PC", "MIS", "FCT", "PCB", "SMT", "CNC", "PLC", "SCADA",
        "CAD", "CAM", "BIM", "RF", "LTE", "LAN", "WAN", "VPN", "DNS", "TCP", "IP", "VOIP",
        "OS", "VM", "VDI", "SAN", "NAS", "HPC", "GPU", "CPU", "FPGA", "ASIC",
        "APAC", "EMEA", "ASEAN", "MNC", "SME", "B2B", "B2C", "M365", "O365", "AD",
        "PHP", "HTML", "CSS", "JS", "TS", "NET", "II", "III", "IV", "VI", "PE", "STEM",
    }
)

TITLE_LOWER_WORDS: frozenset[str] = frozenset(
    {"of", "and", "or", "for", "in", "on", "to", "at", "by", "the", "a", "an", "with", "as"}
)

TITLE_CJK_SPAN_RE = re.compile(
    r"[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff\uac00-\ud7af]+"
    r"(?:\s*[&/|,·•\-–—]\s*[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff\uac00-\ud7af]+)*"
)

_TITLE_SALARY_PREFIX = (
    r"(?:(?:monthly|annual|yearly|basic|gross|nett|starting|competitive|attractive)\s+)?"
    r"(?:(?:salary|pay|package|remuneration)\s*[:\-–—]?\s*)?"
    r"(?:(?:up\s+to|from|starting\s+(?:from|at)|min(?:imum)?|max(?:imum)?|approx\.?|around|~|>=|<=)\s*)?"
)
_TITLE_SALARY_PERIOD = (
    r"(?:\s*(?:per\s+|/\s*)?(?:month|mth|mo|year|yr|annum|annually|monthly|hour|hr|day|week|wk|p\.a\.|pa)\b)?"
)
_TITLE_SALARY_SUFFIX = (
    r"(?:\s*(?:\+\s*(?:allowances?|commissions?|bonus(?:es)?|benefits|epf|socso)|\+|basic|gross|nett|nego(?:tiable)?))*"
)

TITLE_SALARY_RANGE_RE = re.compile(
    r"(?i)"
    + _TITLE_SALARY_PREFIX
    + r"(?:RM|MYR|SGD|USD|S\$|US\$|\$)\s*"
    + r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?:k\b)?\s*"
    + r"(?:-|–|—|~|to)\s*"
    + r"(?:RM|MYR|SGD|USD|S\$|US\$|\$)?\s*"
    + r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?:k\b)?"
    + _TITLE_SALARY_PERIOD
    + _TITLE_SALARY_SUFFIX
)

TITLE_SALARY_SINGLE_RE = re.compile(
    r"(?i)"
    + _TITLE_SALARY_PREFIX
    + r"(?:RM|MYR|SGD|USD|S\$|US\$|\$)\s*"
    + r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*k\b|\d{3,}(?:\.\d+)?)"
    + _TITLE_SALARY_PERIOD
    + _TITLE_SALARY_SUFFIX
)

TITLE_SALARY_POST_CURRENCY_RE = re.compile(
    r"(?i)"
    + _TITLE_SALARY_PREFIX
    + r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*k|\d{3,}(?:\.\d+)?)"
    + r"(?:\s*(?:-|–|—|~|to)\s*(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*k|\d{3,}(?:\.\d+)?))?"
    + r"\s*(?:RM|MYR|SGD|USD)\b"
    + _TITLE_SALARY_PERIOD
    + _TITLE_SALARY_SUFFIX
)

TITLE_PERK_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(?:fresh\s+grad(?:s|uate|uates)?|new\s+grad(?:s|uate|uates)?|graduates?|entry[- ]?level|beginners?)\s+(?:are\s+)?(?:welcome[d]?|encouraged(?:\s+to\s+apply)?|may\s+apply|can\s+apply|invited(?:\s+to\s+apply)?|ok)\b",
        r"\b(?:welcome[d]?|open\s+(?:to|for)|suitable\s+for)\s+(?:fresh\s+grad(?:s|uate|uates)?|new\s+grad(?:s|uate|uates)?|graduates?)\b",
        r"\b(?:full\s+|paid\s+|comprehensive\s+|free\s+|on[- ]the[- ]job\s+)?training\s+(?:will\s+be\s+)?(?:provided|available|given|included)\b",
        r"\bpaid\s+training\b",
        r"\b(?:no|without)\s+(?:prior\s+)?experience\s+(?:required|needed|necessary)\b",
        r"\bwith\s+or\s+without\s+experience\b",
        r"\b(?:urgent(?:ly)?\s+(?:hiring|needed|required|vacancy|vacancies|recruitment)|hiring\s+now|now\s+hiring|we(?:'re|\s+are)\s+hiring|immediate\s+(?:hiring|start|vacancy|vacancies|joining)|(?:can\s+)?start\s+immediately|fast\s+interview|walk[- ]in\s+interview)\b",
        r"\b\d+\s*(?:\+\s*)?(?:vacancies|positions|headcounts?|openings?|pax)\b",
        r"\b(?:multiple|many|several)\s+(?:vacancies|positions|headcounts?|openings?)\b",
        r"\b(?:attractive|competitive|high|good|lucrative|generous|excellent)\s+(?:salary|pay|package|remuneration|benefits|commission|bonus(?:es)?|allowance(?:s)?)\b",
        r"\b(?:uncapped|high)\s+commission\b",
        r"\b(?:performance|annual|sign[- ]?on|joining|contract\s+completion|guaranteed)\s+bonus(?:es)?\b",
        r"\b(?:transport|meal|food|shift|housing|parking|travel|phone|mobile|medical|petrol|fuel|night\s+shift|standby|on[- ]call|car|outstation)\s+allowance(?:s)?(?:\s+provided)?\b",
        r"\b(?:allowance|benefits|accommodation|hostel|shuttle|transport|laptop|equipment|meals?|lunch|parking)\s+provided\b",
        r"\bfree\s+(?:parking|meals?|lunch|accommodation|hostel|shuttle|transport|gym)\b",
        r"\b(?:medical|dental|optical|insurance)\s+(?:benefits|coverage|claim)\b",
        r"\bepf\s*(?:&|and|\+|/)\s*socso(?:\s*(?:&|and|\+|/)\s*eis)?\b",
        r"\b(?:visa\s+sponsorship|relocation\s+(?:provided|assistance|package|support))\b",
        r"\b(?:near|next\s+to|walking\s+distance\s+to)\s+(?:lrt|mrt|ktm|monorail|public\s+transport)(?:\s+station)?\b",
        r"\b5[- ]?days?\s+work(?:ing)?(?:\s+week)?\b",
        r"\bmon(?:day)?\s*(?:-|–|—|to)\s*fri(?:day)?\b",
        r"\b(?:normal\s+working\s+hours|office\s+hours|no\s+shift|flexible\s+(?:working\s+)?hours|flexi[- ]?hours|work[- ]?life\s+balance|career\s+(?:growth|progression|advancement))\b",
        r"\b(?:high\s+basic|basic\s*\+\s*(?:commission|allowance|bonus))\b",
    )
)


def _clean_title_edges(text: str) -> str:
    text = normalize_whitespace(text)
    text = re.sub(r"^[\s\-–—|,/:;•·~+*!@]+", "", text)
    text = re.sub(r"[\s\-–—|,/:;•·~+*!@]+$", "", text)
    return normalize_whitespace(text)


def _strip_title_salary_and_perks(text: str) -> str:
    text = TITLE_SALARY_RANGE_RE.sub(" ", text)
    text = TITLE_SALARY_SINGLE_RE.sub(" ", text)
    text = TITLE_SALARY_POST_CURRENCY_RE.sub(" ", text)
    for pattern in TITLE_PERK_PATTERNS:
        text = pattern.sub(" ", text)
    return normalize_whitespace(text)


def _is_title_location_phrase(text: str) -> bool:
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return False

    explicit_based = False
    prefix_match = re.match(
        r"(?i)^(?:(?:work\s+)?location\s*[:\-]?\s*|(?:based|located|stationed)\s+(?:in|at|@)?\s*|(?:in|at|@|for)\s+)(.+)$",
        cleaned,
    )
    if prefix_match:
        prefix = cleaned[: prefix_match.start(1)].lower()
        if any(tok in prefix for tok in ("based", "located", "stationed", "location")):
            explicit_based = True
        cleaned = _clean_title_edges(prefix_match.group(1))

    if re.search(r"(?i)(?:\s+|-)based$", cleaned):
        cleaned = re.sub(r"(?i)(?:\s+|-)based$", "", cleaned).strip()
        # Require a known locality before "-based" so phrases like "cloud-based" are preserved.
        explicit_based = False

    cleaned = re.sub(r"(?i)\s+(?:branch|office|site|hub)$", "", cleaned).strip()
    if not cleaned:
        return False

    parts = [
        _clean_title_edges(part)
        for part in re.split(
            r"(?i)\s*(?:,|/|\||&|\+|;|•|–|—|\band\b|\bdan\b|\bor\b|\batau\b)\s*",
            cleaned,
        )
    ]
    parts = [part for part in parts if part]
    if not parts:
        return False

    all_known = True
    for part in parts:
        lower = part.lower()
        if lower in TITLE_LOCATION_TERMS or part == "MY":
            continue
        if "-" in part and all(
            sub.strip().lower() in TITLE_LOCATION_TERMS or sub.strip() == "MY"
            for sub in part.split("-")
            if sub.strip()
        ):
            continue
        all_known = False
        break

    if all_known:
        return True

    if explicit_based:
        words = re.findall(r"[A-Za-z]+", cleaned)
        if 1 <= len(words) <= 5 and not any(w.lower() in TITLE_ROLE_HINT_WORDS for w in words):
            return True

    return False


def _is_unwanted_title_segment(text: str) -> bool:
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return True

    lower = cleaned.lower()
    if lower in TITLE_WORK_ARRANGEMENT_TERMS or lower in TITLE_URGENCY_TERMS:
        return True
    if _is_title_location_phrase(cleaned):
        return True

    after_sp = _clean_title_edges(_strip_title_salary_and_perks(cleaned))
    if not after_sp:
        return True
    if after_sp != cleaned:
        return _is_unwanted_title_segment(after_sp)

    subparts = [
        _clean_title_edges(part)
        for part in re.split(r"(?i)\s*(?:\||/|;|•|–|—|,|\band\b|\bdan\b|&|\+)\s*", cleaned)
    ]
    subparts = [part for part in subparts if part]
    if len(subparts) > 1 and all(_is_unwanted_title_segment(part) for part in subparts):
        return True
    return False


def _clean_title_bracket_inner(inner: str) -> str:
    original = normalize_whitespace(inner)
    if not original or _is_unwanted_title_segment(original):
        return ""

    cleaned = _strip_title_salary_and_perks(original)
    based_match = re.search(
        r"(?i)\b(?:based|located|stationed)\s+(?:in|at|@)?\s*[^()\[\]{}]+$",
        cleaned,
    )
    if based_match and _is_title_location_phrase(based_match.group(0)):
        cleaned = cleaned[: based_match.start()]

    in_loc_match = re.search(r"(?i)\b(?:in|at|@)\s+([^()\[\]{}]+)$", cleaned)
    if in_loc_match and _is_title_location_phrase(in_loc_match.group(1)):
        cleaned = cleaned[: in_loc_match.start()]

    cleaned = _clean_title_edges(cleaned)
    if not cleaned or _is_unwanted_title_segment(cleaned):
        return ""

    tokens = re.split(r"(\s*(?:\||/|;|•|–|—|,)\s*)", cleaned)
    kept: list[tuple[str, str]] = []
    dropped_any = False
    pending_sep = ""
    for tok in tokens:
        if re.fullmatch(r"\s*(?:\||/|;|•|–|—|,)\s*", tok):
            pending_sep = tok
            continue
        part = _clean_title_edges(tok)
        if part and not _is_unwanted_title_segment(part):
            kept.append((pending_sep, part))
        elif part:
            dropped_any = True
        pending_sep = ""

    if not kept:
        return ""
    if not dropped_any:
        return cleaned

    rebuilt = kept[0][1]
    for sep, part in kept[1:]:
        sep_clean = sep.strip()
        if sep_clean == ",":
            rebuilt += ", " + part
        elif sep_clean == "/" and not (sep.startswith(" ") or sep.endswith(" ")):
            rebuilt += "/" + part
        else:
            rebuilt += f" {sep_clean} " + part
    return _clean_title_edges(rebuilt)


def _title_case_all_caps(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters or text != text.upper():
        return text

    parts = re.split(r"([A-Za-z0-9]+(?:'[A-Za-z]+)?)", text)
    first_word = True
    after_major_sep = False
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if re.fullmatch(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", part):
            upper = part.upper()
            lower = part.lower()
            if upper in TITLE_PRESERVED_ACRONYMS:
                out.append(upper)
            elif not first_word and not after_major_sep and lower in TITLE_LOWER_WORDS:
                out.append(lower)
            else:
                out.append(lower.capitalize())
            first_word = False
            after_major_sep = False
        else:
            out.append(part)
            if any(ch in part for ch in "-–—|:/("):
                after_major_sep = True
    return "".join(out)


def normalize_job_title(title: str | None) -> str:
    """Clean noisy salary, location, perk, and formatting artifacts from a job title."""
    raw = normalize_whitespace(html.unescape(title)) if title else ""
    if not raw:
        return ""

    text = raw

    # Strip CJK/non-Latin translated tags when an English/Latin title is present
    if re.search(r"[A-Za-z]", text):
        text = TITLE_CJK_SPAN_RE.sub(" ", text)

    def _replace_bracket(match: re.Match[str]) -> str:
        open_ch, inner, close_ch = match.group(1), match.group(2), match.group(3)
        cleaned_inner = _clean_title_bracket_inner(inner)
        if not cleaned_inner:
            return " "
        if open_ch == "(" and cleaned_inner.lower() in {"s", "es"}:
            return f"{open_ch}{cleaned_inner}{close_ch}"
        return f" {open_ch}{cleaned_inner}{close_ch} "

    for _ in range(3):
        updated = re.sub(r"(\()([^()]*?)(\))", _replace_bracket, text)
        updated = re.sub(r"(\[)([^\[\]]*?)(\])", _replace_bracket, updated)
        updated = re.sub(r"(\{)([^{}]*?)(\})", _replace_bracket, updated)
        if updated == text:
            break
        text = updated

    # Strip leading requisition / internal job-grade prefixes like "11 - " or "REQ-123:"
    req_match = re.match(
        r"^\s*(?:#?\d{1,6}|(?:REQ|JR|JOB)[- ]?\d+)\s*[-–—|:]\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if req_match and req_match.group(1).strip():
        text = req_match.group(1)

    text = _strip_title_salary_and_perks(text)

    # Strip leading/trailing "<known location>-based" modifiers (e.g. "KL-based Software Engineer")
    lead_based = re.match(r"(?i)^([A-Za-z.\s']+?)[-\s]+based\b\s+(.+)$", text)
    if lead_based and _is_title_location_phrase(lead_based.group(1)):
        text = lead_based.group(2)

    if "|" in text:
        kept_pipes = [
            part
            for part in (_clean_title_edges(seg) for seg in text.split("|"))
            if part and not _is_unwanted_title_segment(part)
        ]
        if kept_pipes:
            text = " | ".join(kept_pipes)

    for _ in range(5):
        changed = False
        based_tail = re.search(
            r"(?i)(?:\s*[-–—|,/:;•]\s*|\s+)((?:based|located|stationed)\s+(?:in|at|@)?\s*.+)$",
            text,
        )
        if based_tail and _is_title_location_phrase(based_tail.group(1)):
            candidate = _clean_title_edges(text[: based_tail.start()])
            if candidate:
                text = candidate
                changed = True
                continue

        delims = list(re.finditer(r"(?:\s*[-–—|,/:;•@]\s*|\s+(?:in|at|@)\s+)", text))
        for dm in delims:
            if dm.start() == 0:
                continue
            if dm.group(0) == "-" and re.search(
                r"(?i)\b(?:non|ex|pan|trans|co|re|pre|post|sub)$",
                text[: dm.start()],
            ):
                continue
            tail = text[dm.end() :]
            if _is_unwanted_title_segment(tail):
                candidate = _clean_title_edges(text[: dm.start()])
                if candidate:
                    text = candidate
                    changed = True
                    break
        if changed:
            continue

        for dm in reversed(delims):
            if dm.end() >= len(text):
                continue
            head = text[: dm.start()]
            if _is_unwanted_title_segment(head):
                candidate = _clean_title_edges(text[dm.end() :])
                if candidate:
                    text = candidate
                    changed = True
                    break
        if not changed:
            break

    text = re.sub(r"\(\s*\)|\[\s*\]|\{\s*\}", " ", text)
    text = re.sub(r"([A-Za-z0-9])\((?!e?s\))", r"\1 (", text)
    text = re.sub(r"\)([A-Za-z0-9])", r") \1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = _clean_title_edges(text)
    text = _title_case_all_caps(text)

    return text or raw

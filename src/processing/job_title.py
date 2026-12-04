from __future__ import annotations

from dataclasses import dataclass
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

TITLE_COMPANY_ROLE_GUARD_WORDS: frozenset[str] = TITLE_ROLE_HINT_WORDS | frozenset(
    {
        "crew",
        "clerk",
        "cashier",
        "recruiter",
        "auditor",
        "accountant",
        "sales",
        "advisor",
        "planner",
        "controller",
        "representative",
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

TITLE_LANGUAGE_TERMS: frozenset[str] = frozenset(
    {
        "mandarin",
        "cantonese",
        "hokkien",
        "hakka",
        "teochew",
        "chinese",
        "putonghua",
        "english",
        "malay",
        "bahasa",
        "bahasa melayu",
        "bahasa malaysia",
        "japanese",
        "korean",
        "thai",
        "vietnamese",
        "indonesian",
        "bahasa indonesia",
        "tamil",
        "hindi",
        "tagalog",
        "filipino",
        "arabic",
        "french",
        "german",
        "spanish",
        "burmese",
        "myanmar",
        "khmer",
        "lao",
        "russian",
        "portuguese",
        "italian",
        "dutch",
    }
)

TITLE_PAIRED_LANGUAGE_CODES: frozenset[str] = frozenset({"bm", "bi", "bc"})

TITLE_EDUCATION_LEVEL_TERMS: frozenset[str] = frozenset(
    {
        "spm",
        "stpm",
        "pmr",
        "pt3",
        "uec",
        "skm",
        "diploma",
        "degree",
        "bachelor",
        "bachelor's",
        "master",
        "master's",
        "phd",
    }
)

TITLE_LANGUAGE_ROLE_RE = re.compile(
    r"\b(?:teacher|teachers|tutor|tutors|lecturer|lecturers|instructor|instructors"
    r"|educator|educators|translator|translators|interpreter|interpreters"
    r"|linguist|linguists|transcriber|transcribers|proofreader|proofreaders"
    r"|copywriter|copywriters|editor|editors|writer|writers)\b",
    re.IGNORECASE,
)

_TITLE_LANGUAGE_ALT = "|".join(
    re.escape(term) for term in sorted(TITLE_LANGUAGE_TERMS, key=len, reverse=True)
)
_TITLE_LANGUAGE_LIST = (
    rf"(?:{_TITLE_LANGUAGE_ALT})"
    rf"(?:\s*(?:/|&|,|\+|\band\b|\bor\b|\bdan\b|\batau\b)\s*(?:{_TITLE_LANGUAGE_ALT}|bm|bi|bc))*"
)

TITLE_LANGUAGE_REQUIREMENT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\b(?:fluent\s+in|proficient\s+in|proficiency\s+in|fluency\s+in"
        rf"|(?:able\s+to\s+|can\s+|must\s+)?(?:speak|read|write|communicate\s+in)"
        rf"(?:\s*(?:&|and|/)\s*(?:speak|read|write))*)\s+{_TITLE_LANGUAGE_LIST}"
        rf"(?:\s+(?:speaker[s]?|speaking|language|required|preferred|only|proficient|fluent))?\b",
        rf"\b{_TITLE_LANGUAGE_LIST}[\s-]+(?:speaker[s]?|speaking|proficient|proficiency|fluent|fluency|literate|required|preferred|only)\b",
        rf"\b(?:bilingual|trilingual|multilingual)(?:[\s-]+(?:speaker[s]?|speaking|required|preferred|only))?(?:\s+(?:in\s+)?{_TITLE_LANGUAGE_LIST})?\b",
        r"\b(?:topik|jlpt|hsk|ielts|toefl|muet|cefr)\s*[a-z0-9./+-]*(?:\s*(?:and|&|or)\s+(?:above|higher)|\+|\s*or\s+equivalent)?\b",
    )
)

TITLE_LEADING_LANGUAGE_SPEAKER_RE = re.compile(
    rf"^(?:{_TITLE_LANGUAGE_LIST}[\s-]+(?:speaking|speaker[s]?)"
    rf"|(?:bilingual|trilingual|multilingual)(?:[\s-]+(?:speaking|speaker[s]?))?)"
    rf"(?:\s*[-–—|:,]\s*|\s+)(.+)$",
    re.IGNORECASE,
)

TITLE_GENERAL_REQUIREMENT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(?:min(?:imum)?\.?\s+|at\s+least\s+|with\s+)?\d+\s*(?:\+|(?:-|–|—|to)\s*\d+)?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:relevant\s+|working\s+|work\s+)?exp(?:erience)?(?:\s*(?:required|needed|preferred|and\s+above|&\s*above|or\s+above|min(?:imum)?))?\b",
        r"\b(?:prior\s+|relevant\s+|working\s+)?experience\s+(?:required|needed|preferred|is\s+a\s+must)\b",
        r"\bexperienced\s+(?:only|candidates?\s+only|required)\b",
        r"\bmin(?:imum)?\.?\s+(?:spm|stpm|pmr|pt3|uec|skm|diploma|degree|bachelor(?:'s)?|master(?:'s)?|phd)(?:\s*(?:/|&|and|or)\s*(?:spm|stpm|diploma|degree|above))*\b",
        r"\b(?:spm|stpm|pmr|pt3|uec|skm|diploma|degree|bachelor(?:'s)?|master(?:'s)?)\s+(?:and\s+above|&\s*above|or\s+above|holder[s]?|required|needed|preferred|only)\b",
        r"\b(?:must\s+have\s+|with\s+|possess(?:ing)?\s+|require[ds]?\s+)?own\s+(?:transport(?:ation)?|car|vehicle|motorcycle|motorbike)\b",
        r"\b(?:valid\s+)?(?:driving|driver(?:'s)?|class\s+[a-z0-9]+|gdl|psv)\s+licen[cs]e(?:\s+(?:required|needed|preferred|holder))?\b",
        r"\b(?:willing|able|ready|open)\s+to\s+(?:travel|work\s+shifts?|work\s+on\s+weekends?|work\s+overtime|relocate|start\s+immediately)\b",
        r"\b(?:outstation\s+travel|travel(?:ling|ing)?\s+required)\b",
        r"\b(?:open\s+to\s+|for\s+)?(?:malaysians?|locals?|malaysian\s+citizens?|pr|permanent\s+residents?|bumiputera)\s+only\b",
        r"\b(?:malaysian\s+citizens?(?:\s+only)?|local\s+malaysians?(?:\s+only)?|non[- ]?bumiputera)\b",
        r"\b(?:male|female)\s+(?:only|preferred|candidates?\s+only)\b",
        r"\bmale\s*(?:/|&|and|or)\s*female\b",
        r"\bage\s*\d{2}\s*(?:-|–|—|to)\s*\d{2}\b",
    )
)

TITLE_COMPANY_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "unknown",
        "confidential",
        "confidential company",
        "private advertiser",
        "undisclosed",
        "n/a",
        "na",
        "none",
    }
)

TITLE_COMPANY_LEGAL_SUFFIX_TOKENS: frozenset[str] = frozenset(
    {
        "sdn", "bhd", "berhad", "pte", "ltd", "limited", "inc", "corp", "corporation",
        "co", "company", "companies", "llc", "llp", "plt", "gmbh", "ag", "sa", "nv", "bv",
        "group", "holdings", "holding", "malaysia", "malaysian", "singapore", "my", "sg", "m",
        "asia", "pacific", "apac", "asean", "emea", "global", "international", "intl",
        "of", "the", "and", "for", "in",
    }
)

TITLE_COMPANY_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "sdn", "bhd", "berhad", "pte", "ltd", "limited", "inc", "corp", "corporation",
        "co", "company", "companies", "llc", "llp", "plt", "gmbh", "ag", "sa", "nv", "bv",
        "group", "holdings", "holding", "enterprise", "enterprises", "ventures", "venture",
        "partners", "partner", "associates", "associate", "international", "intl", "global",
        "worldwide", "national", "regional", "local", "asia", "pacific", "apac", "asean",
        "emea", "malaysia", "malaysian", "singapore", "my", "sg", "m", "hq", "headquarters",
        "branch", "outlet", "store", "stores", "hub", "centre", "center", "central", "office",
        "site", "plant", "factory", "warehouse", "division", "department", "unit", "team",
        "formerly", "known", "as", "the", "and", "of", "for", "in", "at", "by", "on", "to",
        "or", "with", "from", "is", "be", "do", "go", "no", "so", "up", "us", "we", "an", "if",
        "me", "he", "services", "service", "solutions", "solution", "technology", "technologies",
        "tech", "systems", "system", "software", "hardware", "digital", "data", "cloud",
        "network", "networks", "networking", "telecom", "telecommunications", "communications",
        "communication", "computing", "computer", "computers", "electronics", "electronic",
        "electrical", "engineering", "industrial", "industries", "industry", "manufacturing",
        "precision", "automation", "integration", "consulting", "consultancy", "consultants",
        "advisory", "recruitment", "staffing", "talents", "talent", "resources", "human",
        "manpower", "agensi", "pekerjaan", "management", "operations", "operation", "logistics",
        "supply", "supplies", "distribution", "distributor", "trading", "marketing", "media",
        "retail", "food", "foods", "beverage", "beverages", "restaurants", "restaurant",
        "hotel", "hotels", "hospitality", "hospital", "medical", "healthcare", "health",
        "pharma", "pharmaceutical", "education", "school", "schools", "college", "university",
        "academy", "institute", "financial", "finance", "bank", "banking", "capital",
        "insurance", "brokers", "broker", "securities", "investment", "investments", "property",
        "properties", "development", "construction", "energy", "power", "oil", "gas", "marine",
        "heavy", "chemical", "packaging", "paper", "products", "product", "sales", "support",
        "security", "cybersecurity", "information", "infotech", "business", "commercial",
        "general", "united", "first", "new", "smart", "pro", "plus", "star", "one", "best",
        "top", "prime", "elite", "advanced", "modern", "future", "next", "direct", "express",
        "fast", "super", "mega", "micro", "macro", "auto", "air", "sea", "land", "city", "town",
        "park", "garden", "plaza", "mall", "tower", "square", "point", "place", "avenue",
        "street", "road", "jalan", "bandar", "taman", "kampung", "bukit", "sungai", "kota",
        "pulau", "dataran", "pandu", "lalu", "web", "app", "apps", "mobile", "cyber", "ops",
        "dev", "infra", "infrastructure", "core", "north", "south", "east", "west", "america",
        "europe", "world", "life", "care", "club", "house", "home", "time", "blue", "green",
        "red", "white", "black", "gold", "silver", "diamond", "airlines", "airline", "charity",
        "welfare", "jewels", "jewellery", "jewelry", "laundry", "convenience", "living",
        "coffee", "tea", "bean", "leaf", "cycle", "sun", "hope",
    }
    | set(TITLE_LOCATION_TERMS)
    | set(TITLE_COMPANY_ROLE_GUARD_WORDS)
    | {a.lower() for a in TITLE_PRESERVED_ACRONYMS}
)


@dataclass(frozen=True)
class _CompanyClause:
    core_tokens: tuple[str, ...]
    distinctive_tokens: tuple[str, ...]
    core_prefix_bigram: tuple[str, str] | None
    joined_forms: frozenset[str]


@dataclass(frozen=True)
class _CompanyMatcher:
    clauses: tuple[_CompanyClause, ...]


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


def _normalize_apostrophes(text: str) -> str:
    return (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("`", "'")
        .replace("\u00b4", "'")
    )


def _company_tokens(text: str) -> list[str]:
    normalized = _normalize_apostrophes(text).lower()
    return re.findall(r"[a-z0-9]+(?:['&][a-z0-9]+)*", normalized)


def _canonical_token_variants(token: str) -> set[str]:
    variants = {token}
    no_apos = token.replace("'", "")
    variants.add(no_apos)
    if token.endswith("'s") and len(token) > 3:
        variants.add(token[:-2])
    return variants


def _extract_hyphen_joined_forms(text: str) -> set[str]:
    normalized = _normalize_apostrophes(text).lower()
    forms: set[str] = set()
    for match in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)+", normalized):
        joined = match.replace("-", "")
        if len(joined) >= 4 and joined not in TITLE_COMPANY_GENERIC_TOKENS:
            forms.add(joined)
    return forms


def _build_company_matcher(company: str | None) -> _CompanyMatcher | None:
    if not company:
        return None
    cleaned = normalize_whitespace(_normalize_apostrophes(html.unescape(str(company))))
    if not cleaned or cleaned.lower() in TITLE_COMPANY_PLACEHOLDERS:
        return None

    paren_parts = re.findall(r"\(([^()]+)\)", cleaned)
    outer_part = re.sub(r"\([^()]*\)", " ", cleaned)

    clauses: list[_CompanyClause] = []
    for part in (outer_part, *paren_parts):
        part_clean = re.sub(r"(?i)\bformerly\s+known\s+as\b", " ", part).strip()
        raw_tokens = _company_tokens(part_clean)
        if not raw_tokens:
            continue

        core = list(raw_tokens)
        while core and core[0] == "the":
            core.pop(0)
        while core and core[-1] in TITLE_COMPANY_LEGAL_SUFFIX_TOKENS:
            core.pop()
        if not core:
            continue

        distinctive = tuple(
            tok
            for tok in core
            if len(tok.replace("'", "")) >= 2
            and not any(v in TITLE_COMPANY_GENERIC_TOKENS for v in _canonical_token_variants(tok))
        )

        prefix_bigram: tuple[str, str] | None = None
        if len(core) >= 2:
            first, second = core[0], core[1]
            if not (
                first in TITLE_COMPANY_LEGAL_SUFFIX_TOKENS
                and second in TITLE_COMPANY_LEGAL_SUFFIX_TOKENS
            ) and not (
                first in TITLE_LOCATION_TERMS and second in TITLE_LOCATION_TERMS
            ) and not (
                first in TITLE_COMPANY_ROLE_GUARD_WORDS or second in TITLE_COMPANY_ROLE_GUARD_WORDS
            ):
                prefix_bigram = (first, second)

        joined_forms = frozenset(_extract_hyphen_joined_forms(part_clean))
        if distinctive or prefix_bigram or joined_forms:
            clauses.append(
                _CompanyClause(
                    core_tokens=tuple(core),
                    distinctive_tokens=distinctive,
                    core_prefix_bigram=prefix_bigram,
                    joined_forms=joined_forms,
                )
            )

    if not clauses:
        return None
    return _CompanyMatcher(clauses=tuple(clauses))


def _has_contiguous_tokens(tokens: list[str], target: tuple[str, ...]) -> bool:
    if len(target) > len(tokens):
        return False
    target_variants = [_canonical_token_variants(tok) for tok in target]
    token_variants = [_canonical_token_variants(tok) for tok in tokens]
    for i in range(len(tokens) - len(target) + 1):
        if all(token_variants[i + j] & target_variants[j] for j in range(len(target))):
            return True
    return False


def _matches_company_segment(text: str, company_matcher: _CompanyMatcher | None) -> bool:
    if company_matcher is None:
        return False
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return False

    seg_tokens = _company_tokens(cleaned)
    if not seg_tokens:
        return False

    seg_variants: set[str] = set()
    for tok in seg_tokens:
        seg_variants |= _canonical_token_variants(tok)
    seg_variants |= _extract_hyphen_joined_forms(cleaned)

    # Exact or near-exact match to the company core (even if company name contains role-like words)
    stripped_seg = [tok for tok in seg_tokens if tok not in {"at", "by", "for", "in", "the"}]
    while stripped_seg and stripped_seg[-1] in TITLE_COMPANY_LEGAL_SUFFIX_TOKENS:
        stripped_seg.pop()
    for clause in company_matcher.clauses:
        if stripped_seg and len(stripped_seg) == len(clause.core_tokens) and _has_contiguous_tokens(
            stripped_seg, clause.core_tokens
        ):
            return True

    # Never strip a segment that looks like an actual job role title
    if any(tok in TITLE_COMPANY_ROLE_GUARD_WORDS for tok in seg_tokens):
        return False

    seg_content_tokens = list(seg_tokens)
    while seg_content_tokens and seg_content_tokens[0] in {"at", "by", "for", "in", "the", "of"}:
        seg_content_tokens.pop(0)

    for clause in company_matcher.clauses:
        if len(clause.distinctive_tokens) == 1:
            dt = clause.distinctive_tokens[0]
            if _canonical_token_variants(dt) & seg_variants:
                if len(dt.replace("'", "")) == 2 and len(seg_tokens) > 5:
                    continue
                return True
        elif len(clause.distinctive_tokens) >= 2:
            hits = [
                dt
                for dt in clause.distinctive_tokens
                if _canonical_token_variants(dt) & seg_variants
            ]
            if len(hits) >= 2:
                return True
            if (
                len(hits) == 1
                and hits[0] == clause.distinctive_tokens[0]
                and len(hits[0].replace("'", "")) >= 4
            ):
                first_variants = _canonical_token_variants(hits[0])
                if seg_content_tokens and (_canonical_token_variants(seg_content_tokens[0]) & first_variants):
                    return True
                for idx in range(1, len(seg_tokens)):
                    if seg_tokens[idx - 1] in {"by", "at", "for"} and (
                        _canonical_token_variants(seg_tokens[idx]) & first_variants
                    ):
                        return True

        if clause.core_prefix_bigram and _has_contiguous_tokens(seg_tokens, clause.core_prefix_bigram):
            return True

        if clause.joined_forms and (clause.joined_forms & seg_variants):
            return True

    return False


def _clean_title_edges(text: str) -> str:
    text = normalize_whitespace(text)
    text = re.sub(r"^[\s\-–—|,/:;•·~+*!@]+", "", text)
    text = re.sub(r"[\s\-–—|,/:;•·~+*!@]+$", "", text)
    return normalize_whitespace(text)


def _strip_title_salary_perks_and_requirements(
    text: str,
    *,
    strip_language_requirements: bool = True,
) -> str:
    text = TITLE_SALARY_RANGE_RE.sub(" ", text)
    text = TITLE_SALARY_SINGLE_RE.sub(" ", text)
    text = TITLE_SALARY_POST_CURRENCY_RE.sub(" ", text)
    for pattern in TITLE_PERK_PATTERNS:
        text = pattern.sub(" ", text)
    for pattern in TITLE_GENERAL_REQUIREMENT_PATTERNS:
        text = pattern.sub(" ", text)
    if strip_language_requirements:
        for pattern in TITLE_LANGUAGE_REQUIREMENT_PATTERNS:
            text = pattern.sub(" ", text)
    return normalize_whitespace(text)


def _is_title_bare_language_phrase(text: str) -> bool:
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return False

    cleaned = re.sub(
        r"(?i)^(?:language\s*[:\-]?\s*|required\s*[:\-]?\s*|preferred\s*[:\-]?\s*)",
        "",
        cleaned,
    ).strip()
    cleaned = re.sub(
        r"(?i)\s+(?:language|languages|speaker|speakers|speaking|required|preferred|only)$",
        "",
        cleaned,
    ).strip()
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

    has_full_language = False
    for part in parts:
        lower = part.lower()
        if lower in TITLE_LANGUAGE_TERMS:
            has_full_language = True
            continue
        if lower in TITLE_PAIRED_LANGUAGE_CODES:
            continue
        return False
    return has_full_language


def _is_title_education_segment(text: str) -> bool:
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return False
    cleaned = re.sub(r"(?i)\s*(?:and|&|or)\s+above$", "", cleaned).strip()
    if not cleaned:
        return False
    parts = [
        _clean_title_edges(part)
        for part in re.split(r"(?i)\s*(?:,|/|\||&|\+|;|\band\b|\bor\b)\s*", cleaned)
    ]
    parts = [part for part in parts if part]
    return bool(parts) and all(part.lower() in TITLE_EDUCATION_LEVEL_TERMS for part in parts)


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


def _is_unwanted_title_segment(
    text: str,
    *,
    company_matcher: _CompanyMatcher | None = None,
    allow_bare_language: bool = True,
    strip_language_requirements: bool = True,
) -> bool:
    cleaned = _clean_title_edges(text)
    if not cleaned:
        return True

    lower = cleaned.lower()
    if lower in TITLE_WORK_ARRANGEMENT_TERMS or lower in TITLE_URGENCY_TERMS:
        return True
    if _is_title_location_phrase(cleaned):
        return True
    if allow_bare_language and _is_title_bare_language_phrase(cleaned):
        return True
    if _is_title_education_segment(cleaned):
        return True
    if (
        not re.search(r"[|/;•]", cleaned)
        and ("," not in cleaned or re.search(r"(?i)\bby\s+", cleaned))
        and _matches_company_segment(cleaned, company_matcher)
    ):
        return True

    after_sp = _clean_title_edges(
        _strip_title_salary_perks_and_requirements(
            cleaned,
            strip_language_requirements=strip_language_requirements,
        )
    )
    if not after_sp:
        return True
    if after_sp != cleaned:
        return _is_unwanted_title_segment(
            after_sp,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        )

    subparts = [
        _clean_title_edges(part)
        for part in re.split(r"(?i)\s*(?:\||/|;|•|–|—|,|\band\b|\bdan\b|&|\+)\s*", cleaned)
    ]
    subparts = [part for part in subparts if part]
    if len(subparts) > 1 and all(
        _is_unwanted_title_segment(
            part,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        )
        for part in subparts
    ):
        return True
    return False


def _clean_title_bracket_inner(
    inner: str,
    *,
    company_matcher: _CompanyMatcher | None = None,
    allow_bare_language: bool = True,
    strip_language_requirements: bool = True,
) -> str:
    original = normalize_whitespace(inner)
    if not original:
        return ""

    # Check whole bracket first when it has no multi-facet separators (handles nested branch notes too).
    if not re.search(r"[|/;•]", original) and (
        _matches_company_segment(original, company_matcher)
        if "," not in original or re.search(r"(?i)\bby\s+", original)
        else False
    ):
        return ""

    if not re.search(r"[()\[\]{}]", original) and _is_unwanted_title_segment(
        original,
        company_matcher=company_matcher,
        allow_bare_language=allow_bare_language,
        strip_language_requirements=strip_language_requirements,
    ):
        return ""

    # Process any nested brackets inside this bracket span.
    if re.search(r"[(\[{]", original):
        processed_nested = _process_title_brackets(
            original,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        )
        original = normalize_whitespace(processed_nested)
        if not original or _is_unwanted_title_segment(
            original,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        ):
            return ""

    cleaned = _strip_title_salary_perks_and_requirements(
        original,
        strip_language_requirements=strip_language_requirements,
    )
    based_match = re.search(
        r"(?i)\b(?:based|located|stationed)\s+(?:in|at|@)?\s*[^()\[\]{}]+$",
        cleaned,
    )
    if based_match and _is_title_location_phrase(based_match.group(0)):
        cleaned = cleaned[: based_match.start()]

    in_loc_match = re.search(r"(?i)\b(?:in|at|@)\s+([^()\[\]{}]+)$", cleaned)
    if in_loc_match and (
        _is_title_location_phrase(in_loc_match.group(1))
        or _matches_company_segment(in_loc_match.group(1), company_matcher)
    ):
        cleaned = cleaned[: in_loc_match.start()]

    cleaned = _clean_title_edges(cleaned)
    if not cleaned or _is_unwanted_title_segment(
        cleaned,
        company_matcher=company_matcher,
        allow_bare_language=allow_bare_language,
        strip_language_requirements=strip_language_requirements,
    ):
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
        if part and not _is_unwanted_title_segment(
            part,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        ):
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


_BRACKET_PAIRS: dict[str, str] = {"(": ")", "[": "]", "{": "}"}


def _process_title_brackets(
    text: str,
    *,
    company_matcher: _CompanyMatcher | None = None,
    allow_bare_language: bool = True,
    strip_language_requirements: bool = True,
) -> str:
    """Process top-level balanced bracket groups, handling nested brackets cleanly."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        close_ch = _BRACKET_PAIRS.get(ch)
        if close_ch is None:
            out.append(ch)
            i += 1
            continue

        depth = 1
        j = i + 1
        while j < n and depth > 0:
            if text[j] == ch:
                depth += 1
            elif text[j] == close_ch:
                depth -= 1
            j += 1

        if depth != 0:
            out.append(ch)
            i += 1
            continue

        inner = text[i + 1 : j - 1]
        cleaned_inner = _clean_title_bracket_inner(
            inner,
            company_matcher=company_matcher,
            allow_bare_language=allow_bare_language,
            strip_language_requirements=strip_language_requirements,
        )
        if not cleaned_inner:
            out.append(" ")
        elif ch == "(" and cleaned_inner.lower() in {"s", "es"}:
            out.append(f"{ch}{cleaned_inner}{close_ch}")
        else:
            out.append(f" {ch}{cleaned_inner}{close_ch} ")
        i = j

    return "".join(out)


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


def normalize_job_title(title: str | None, company: str | None = None) -> str:
    """Clean noisy salary, location, perk, requirement, company/branch, and formatting artifacts from a job title."""
    raw = normalize_whitespace(html.unescape(title)) if title else ""
    if not raw:
        return ""

    text = raw
    company_matcher = _build_company_matcher(company)
    is_language_role = bool(TITLE_LANGUAGE_ROLE_RE.search(text))
    allow_bare_language = not is_language_role
    strip_language_requirements = not is_language_role

    # Strip CJK/non-Latin translated tags when an English/Latin title is present
    if re.search(r"[A-Za-z]", text):
        text = TITLE_CJK_SPAN_RE.sub(" ", text)

    text = _process_title_brackets(
        text,
        company_matcher=company_matcher,
        allow_bare_language=allow_bare_language,
        strip_language_requirements=strip_language_requirements,
    )

    # Strip leading requisition / internal job-grade prefixes like "11 - " or "REQ-123:"
    req_match = re.match(
        r"^\s*(?:#?\d{1,6}|(?:REQ|JR|JOB)[- ]?\d+)\s*[-–—|:]\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if req_match and req_match.group(1).strip():
        text = req_match.group(1)

    text = _strip_title_salary_perks_and_requirements(
        text,
        strip_language_requirements=strip_language_requirements,
    )

    # Strip leading/trailing "<known location>-based" modifiers (e.g. "KL-based Software Engineer")
    lead_based = re.match(r"(?i)^([A-Za-z.\s']+?)[-\s]+based\b\s+(.+)$", text)
    if lead_based and _is_title_location_phrase(lead_based.group(1)):
        text = lead_based.group(2)

    if strip_language_requirements:
        lead_lang = TITLE_LEADING_LANGUAGE_SPEAKER_RE.match(text)
        if lead_lang and lead_lang.group(1).strip():
            text = lead_lang.group(1)

    if "|" in text:
        kept_pipes = [
            part
            for part in (_clean_title_edges(seg) for seg in text.split("|"))
            if part
            and not _is_unwanted_title_segment(
                part,
                company_matcher=company_matcher,
                allow_bare_language=allow_bare_language,
                strip_language_requirements=strip_language_requirements,
            )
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
            is_slash_delim = dm.group(0).strip() == "/"
            tail = text[dm.end() :]
            if _is_unwanted_title_segment(
                tail,
                company_matcher=company_matcher,
                allow_bare_language=allow_bare_language and not is_slash_delim,
                strip_language_requirements=strip_language_requirements,
            ):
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
            is_slash_delim = dm.group(0).strip() == "/"
            head = text[: dm.start()]
            if _is_unwanted_title_segment(
                head,
                company_matcher=company_matcher,
                allow_bare_language=allow_bare_language and not is_slash_delim,
                strip_language_requirements=strip_language_requirements,
            ):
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


NON_ICT_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # Retail & store operations (preserve e.g. "Retail IT Support", "SAP Retail Consultant")
        r"\bretail\s+(?:associate|assistant|executive|staff|crew|supervisor|manager|advisor|promoter|sales|officer|coordinator|trainee|intern|operations?)\b",
        r"\b(?:store|outlet|shop|boutique|showroom)\s+(?:associate|assistant|manager|supervisor|crew|staff|keeper)\b",
        r"\b(?:cashier|merchandiser|merchandising|promoter)\b",
        # Sales, business development & commercial account roles (preserve presales / pre-sales & Salesforce)
        r"(?<!\bpre[-–—\s])\bsales\b",
        r"\b(?:telesales|telemarket(?:er|ing))\b",
        r"\bbusiness\s+development\b",
        r"\bchannel\s+(?:manager|executive|director|lead|specialist|partner)\b",
        r"(?<!\btechnical\s)\b(?:key\s+|global\s+|national\s+|regional\s+)?account\s+(?:manager|executive|director|coordinator)\b",
        r"\bclient\s+(?:manager|executive|partner|relationship)\b",
        r"\bcommercial\s+(?:manager|executive|director|lead)\b",
        # Teaching, school & academic roles (preserve e.g. "Senior IT Manager (Education)", "IT Technical Trainer")
        r"\b(?:teachers?|tutors?|lecturers?|professors?|educators?|instructors?)\b",
        r"\bteaching\s+(?:assistant|staff|fellow|intern)\b",
        r"\b(?:school|academic)\s+(?:principal|head|dean|director|coordinator|advisor|counsellor|counselor)\b",
        r"\bschool\s+of\b",
        r"\bhead\s+of\b.*\bschool\b",
        r"\b(?:kindergarten|preschool|pre-school|montessori|tuition)\b",
        r"\badmission(?:s)?\s+(?:executive|officer|counsellor|counselor|advisor|coordinator|manager)\b",
        # Procurement, purchasing & supply chain operations
        r"\bprocurement\b",
        r"\bpurchasing\b",
        r"\b(?:senior\s+|junior\s+|assistant\s+|lead\s+)?buyer\b",
        r"\b(?:strategic\s+)?sourcing\s+(?:specialist|officer|executive|manager|analyst|coordinator|lead)\b",
        r"\b(?:supply\s+chain|logistics|warehouse|inventory|shipping|freight|customs)\s+(?:executive|manager|officer|coordinator|specialist|assistant|clerk|supervisor|planner|operator|admin)\b",
        r"\bstorekeeper\b",
        # HR, recruitment & people operations (preserve HRIS, HR Systems/Tech/Data/Analytics, SAP HR)
        r"(?<!\bsap\s)\bhr\b(?!\s*(?:is|systems?|tech(?:nology)?|software|data|analytics|it)\b)",
        r"\bh\.r\.?(?!\w)",
        r"\bhrbp\b",
        r"\bhuman\s+resources?\b(?!\s*(?:information\s+systems?|systems?|tech(?:nology)?|data|analytics)\b)",
        r"\brecruit(?:er|ers|ment|ing)\b",
        r"\btalent\s+acquisition\b",
        r"\bheadhunter\b",
        r"\bpayroll\b(?!\s*(?:systems?|software|developer|engineer)\b)",
        r"\bcompensation\s*(?:&|and)\s*benefits\b",
        r"\bpeople\s*(?:&|and)\s*culture\b",
        r"\bpeople\s+operations\b",
        r"\b(?:employee|industrial)\s+relations\b",
        # F&B & hospitality service roles
        r"\b(?:kitchen|restaurant|service|floor|cafe|f&b)\s+(?:crew|assistant|staff|helper|hand|supervisor|manager)\b",
        r"\b(?:chef|cook|baker|barista|waiter|waitress|bartender|steward|dishwasher|housekeep(?:er|ing)|concierge|bellboy|bellhop)\b",
        r"\bfood\s+(?:safety|quality)\b",
        # Accounting, finance & tax
        r"\b(?:accountant|bookkeeper|accounts\s+(?:executive|assistant|clerk|officer|manager|receivable|payable)|account\s+(?:assistant|clerk|officer|receivable|payable)|credit\s+control|billing\s+clerk|tax\s+(?:associate|consultant|executive|manager|assistant))\b",
        r"\b(?:finance\s+(?:executive|manager|officer|assistant|clerk|director|controller)|financial\s+(?:controller|advisor|planner|consultant))\b",
        # General clerical, admin & secretarial
        r"\b(?:admin(?:istrative)?\s+(?:clerk|assistant|executive|officer|coordinator)|office\s+admin|receptionist|secretary|personal\s+assistant|executive\s+assistant|data\s+entry|clerical|despatch|dispatch)\b",
        r"\bclerk\b",
        # Marketing, PR, events & non-UI/UX creative roles
        r"\b(?:marketing\s+(?:executive|manager|assistant|officer|specialist|coordinator|intern|director)|digital\s+marketing|social\s+media|copywriter|content\s+(?:writer|creator|moderator)|brand\s+(?:manager|executive)|public\s+relations|pr\s+(?:executive|manager)|event(?:s)?\s+(?:coordinator|manager|executive|planner))\b",
        r"\b(?:graphic\s+designer|interior\s+designer|fashion\s+designer|video\s+editor|photographer|videographer|illustrator)\b",
        # Legal, healthcare, trades, construction, property, customer service & translation
        r"\b(?:lawyer|legal\s+(?:counsel|executive|assistant|officer|manager)|paralegal|solicitor|company\s+secretary)\b",
        r"\b(?:nurse|doctor|physician|pharmacist|dentist|clinic\s+assistant|physiotherapist|optometrist|radiographer|caregiver|veterinarian)\b",
        r"\b(?:driver|delivery\s+rider|courier|forklift|cleaner|janitor|security\s+guard)\b",
        r"\b(?:quantity\s+surveyor|land\s+surveyor|civil\s+engineer|mechanical\s+engineer|chemical\s+engineer|structural\s+engineer|geotechnical\s+engineer|petroleum\s+engineer|marine\s+engineer|construction\s+(?:manager|project\s+manager|engineer|supervisor)|contract\s+executive|property\s+(?:negotiator|executive|manager)|real\s+estate|leasing\s+(?:executive|manager))\b",
        r"\bcustomer\s+service\b",
        r"\b(?:translator|interpreter)s?\b",
    )
)

ICT_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # Core IT / ICT / Computing / Digital / Technology
        r"\b(?:it|ict|mis|itsm|itil|infotech)\b",
        r"\binformation\s+(?:technology|systems?)\b",
        r"\bcomputer\s+(?:science|engineer(?:ing)?|systems?|network|vision|programmer|technician|support|operator)\b",
        r"\b(?:enterprise|digital|business|global|financial)\s+technology\b",
        r"\b(?:head|vp|director)\s+of\s+(?:technology|engineering)\b",
        r"\btechnology\s+(?:consulting|consultant|director|manager|lead|specialist|analyst|architect|engineer|officer|operations|risk|audit|delivery|partner)\b",
        r"\b(?:tech\s+lead|technical\s+lead|technologist|digital\s+transformation)\b",
        r"\bchief\s+(?:technology|information|digital|data|security)\s+officer\b",
        r"\b(?:cto|cio|ciso|cdo)\b",
        # Software & application development
        r"\b(?:software|developer|programmer|coder|swe|sde)\b",
        r"\b(?:full\s*[-]?\s*stack|front\s*[-]?\s*end|back\s*[-]?\s*end)\b",
        r"\b(?:web|mobile|app(?:lication)?)\s+(?:developer|engineer|designer|architect|support|analyst|specialist|consultant|manager|lead|administrator)\b",
        r"\b(?:java|python|php|golang|rust|ruby|scala|kotlin|swift|dart|flutter|react|angular|vue|node\.?js|nodejs|typescript|javascript|dotnet|cobol|abap|ios|android|wordpress|shopify|magento|drupal|laravel|django)\b",
        r"(?:(?<!\w)|asp)\.net\b",
        r"\bc#(?![\w#])",
        r"\bc\+\+(?![\w+])",
        r"\b(?:embedded|firmware|blockchain|web3|api|microservices?|sdk|robotics)\b",
        # Data, AI, ML, BI & Data Center
        r"\bdata\s+(?:scientist|science|engineer(?:ing)?|analyst|analytics|architect|platform|warehouse|modeller|modeler|governance|management|manager|lead|specialist|consultant|ops|operations)\b",
        r"\b(?:big\s+data|database|dba|sql|nosql|etl|elt)\b",
        r"\bdata\s*cent(?:er|re)\b",
        r"\b(?:dcnoc|idc)\b",
        r"\b(?:artificial\s+intelligence|ai|machine\s+learning|ml|mlops|deep\s+learning|nlp|llm|gen\s*ai|generative\s+ai|computer\s+vision|prompt\s+engineer)\b",
        r"\b(?:business\s+intelligence|power\s*bi|tableau|qlik|looker|snowflake|databricks|spark|kafka|hadoop)\b",
        r"\bbi\s+(?:analyst|developer|engineer|consultant|architect|lead|manager|specialist)\b",
        r"\banalytics\s+(?:engineer|analyst|specialist|manager|lead|consultant|architect|director)\b",
        # Cybersecurity & information security
        r"\b(?:cyber\s*security|cyber|information\s+security|infosec|appsec|netsec|cloudsec|devsecops|secops)\b",
        r"\bsecurity\s+(?:engineer|analyst|architect|specialist|consultant|officer|manager|lead|director|administrator|auditor|operations|researcher|tester)\b",
        r"\bsoc\s+(?:analyst|engineer|lead|manager|specialist)\b",
        r"\b(?:penetration\s+tester|pentester|red\s+team|blue\s+team|threat\s+(?:intelligence|hunter|analyst)|siem|iam|pam|grc|iso\s*27001)\b",
        r"\bincident\s+(?:response|responder|manager)\b",
        # Cloud, DevOps, Infrastructure, Networking, Telecom & IoT
        r"\b(?:cloud|devops|site\s+reliability|sre|platform\s+engineer|infrastructure|infra)\b",
        r"\b(?:aws|azure|gcp|google\s+cloud|kubernetes|k8s|docker|terraform|ansible|ci\s*/\s*cd|vmware|virtualization|openstack)\b",
        r"\b(?:network(?:ing)?|noc|sysadmin)\b",
        r"\bsystem(?:s)?\s+(?:administrator|admin|engineer|analyst|architect|specialist|support|developer|manager|lead|operator|integrat(?:ion|or)|consultant|technician)\b",
        r"\bserver\s+(?:administrator|admin|engineer|specialist|support|technician|architect)\b",
        r"\b(?:linux|unix|active\s+directory|mainframe|as\s*400|ibm\s*i)\b",
        r"\bwindows\s+(?:administrator|admin|engineer|server|system)\b",
        r"\bstorage\s+(?:engineer|administrator|architect|specialist)\b",
        r"\b(?:telecom(?:munications?)?|datacom|voip|wireless|5g|4g|lte|fiber\s+optic|cisco|fortinet|firewall|sd-?wan|iot|internet[- ]of[- ]things)\b",
        # Enterprise systems, ERP, CRM & SaaS platforms
        r"\b(?:sap|erp|crm|salesforce|oracle|dynamics\s*365|workday|servicenow|m365|o365|office\s*365|sharepoint|power\s+platform|power\s+apps|peoplesoft|netsuite|odoo|hris|core\s+banking|rpa|uipath)\b",
        r"\b(?:pos|av)\s+systems?\b",
        # QA & software testing
        r"\b(?:qa|quality\s+assurance|sdet|software\s+tester|uat)\b",
        r"\b(?:automation\s+(?:tester|test\s+engineer|engineer)|test\s+(?:engineer|analyst|lead|manager|automation|specialist))\b",
        # UI/UX & product design
        r"\b(?:ui\s*/?\s*ux|ux\s*/?\s*ui|user\s+experience|user\s+interface|product\s+designer|interaction\s+designer)\b",
        r"\bui\s+(?:designer|developer|engineer)\b",
        r"\bux\s+(?:designer|researcher|writer|architect|engineer|lead)\b",
        # IT support, helpdesk & end-user services
        r"\b(?:help\s*desk|service\s*desk|desktop\s+support|technical\s+support|tech\s+support|end\s+user\s+(?:services?|support|computing)|euc|remote\s+support|site\s+support)\b",
        r"\bhardware\s+(?:engineer|support|technician|specialist)\b",
        r"\b(?:pc|laptop)\s+technician\b",
        # IT project/product management, analysis & architecture
        r"\b(?:scrum\s+master|agile\s+(?:coach|delivery|project|master)|product\s+(?:manager|owner)|project\s+manager|program(?:me)?\s+manager|delivery\s+manager|release\s+manager)\b",
        r"\b(?:solution(?:s)?\s+(?:architect|engineer|consultant|delivery)|enterprise\s+architect|technical\s+architect)\b",
        r"\b(?:business\s+analyst|functional\s+(?:analyst|consultant)|presales|pre[- ]sales|technical\s+writer|technical\s+account\s+manager)\b",
    )
)


def is_ict_related_job_title(title: str | None, company: str | None = None) -> bool:
    """Return True if a job title is closely related to the ICT field."""
    if not title:
        return False
    cleaned = (
        normalize_job_title(title, company=company)
        if company
        else normalize_whitespace(html.unescape(title))
    )
    if not cleaned:
        return False
    if any(pattern.search(cleaned) for pattern in NON_ICT_TITLE_PATTERNS):
        return False
    return any(pattern.search(cleaned) for pattern in ICT_TITLE_PATTERNS)



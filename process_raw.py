import argparse
import html
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import psycopg

try:
    import spacy
    from spacy.matcher import PhraseMatcher
except ImportError:  # pragma: no cover - optional runtime fallback
    spacy = None
    PhraseMatcher = None

from analytics.db import load_config, load_db_dsn
from skill_taxonomy import SKILL_TAXONOMY, SkillSpec

_CONFIG = load_config()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL") or _CONFIG.get("processing", "log_level", fallback="INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

SPACY_MODEL = os.getenv("SPACY_MODEL") or _CONFIG.get(
    "processing", "spacy_model", fallback="en_core_web_sm"
)


# ---------------------------------------------------------------------------
# Data structures & curated taxonomies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedSkill:
    skill_name: str
    skill_category: str
    taxonomy_code: str
    confidence_score: Decimal
    extraction_method: str


# Role category mapping rules evaluated in priority order
ROLE_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Cybersecurity",
        (
            r"\bcyber\s*security\b",
            r"\binformation\s+security\b",
            r"\binfosec\b",
            r"\bsecurity\s+(?:engineer|analyst|architect|specialist|consultant|officer|manager|lead)\b",
            r"\bsoc\s+analyst\b",
            r"\bpenetration\s+tester\b",
            r"\bpentester\b",
            r"\bciso\b",
            r"\bdevsecops\b",
            r"\bgrc\b",
        ),
    ),
    (
        "Data Science & AI",
        (
            r"\bdata\s+scientist\b",
            r"\bmachine\s+learning\b",
            r"\bml\s+engineer\b",
            r"\bai\s+(?:engineer|scientist|specialist|researcher|architect|developer)\b",
            r"\bdeep\s+learning\b",
            r"\bnlp\s+engineer\b",
            r"\bcomputer\s+vision\b",
            r"\bgen\s*ai\b",
        ),
    ),
    (
        "Data Engineering",
        (
            r"\bdata\s+engineer\b",
            r"\bbig\s+data\b",
            r"\betl\s+developer\b",
            r"\bdata\s+architect\b",
            r"\bdata\s+platform\b",
            r"\bdatabase\s+(?:administrator|engineer|developer)\b",
            r"\bdba\b",
        ),
    ),
    (
        "Data Analyst",
        (
            r"\bdata\s+analyst\b",
            r"\bbusiness\s+intelligence\b",
            r"\bbi\s+(?:analyst|developer|engineer|consultant)\b",
            r"\banalytics\s+(?:analyst|engineer|specialist|manager|lead)\b",
            r"\breporting\s+analyst\b",
            r"\bpower\s*bi\b",
            r"\btableau\b",
        ),
    ),
    (
        "Cloud & DevOps",
        (
            r"\bdevops\b",
            r"\bsite\s+reliability\b",
            r"\bsre\b",
            r"\bcloud\s+(?:engineer|architect|specialist|consultant|administrator|developer)\b",
            r"\bplatform\s+engineer\b",
            r"\baws\s+(?:engineer|architect)\b",
            r"\bazure\s+(?:engineer|architect)\b",
            r"\bkubernetes\b",
        ),
    ),
    (
        "QA & Testing",
        (
            r"\bqa\b",
            r"\bquality\s+assurance\b",
            r"\btest\s+(?:engineer|analyst|lead|manager|automation)\b",
            r"\bsoftware\s+tester\b",
            r"\bsdet\b",
            r"\bautomation\s+tester\b",
        ),
    ),
    (
        "UI/UX & Product Design",
        (
            r"\bui\s*/?\s*ux\b",
            r"\bux\s*/?\s*ui\b",
            r"\buser\s+experience\b",
            r"\bproduct\s+designer\b",
            r"\bui\s+designer\b",
            r"\bux\s+(?:designer|researcher)\b",
        ),
    ),
    (
        "Enterprise Systems & ERP",
        (
            r"\bsap\b",
            r"\berp\b",
            r"\bsalesforce\b",
            r"\bdynamics\s+365\b",
            r"\boracle\s+(?:fusion|ebs|functional|consultant)\b",
            r"\bworkday\b",
            r"\bservicenow\b",
        ),
    ),
    (
        "IT Infrastructure",
        (
            r"\bnetwork\s+(?:engineer|administrator|specialist|architect|analyst)\b",
            r"\bsystem(?:s)?\s+(?:administrator|engineer|specialist|analyst)\b",
            r"\binfrastructure\b",
            r"\bsysadmin\b",
            r"\blinux\s+(?:administrator|engineer)\b",
            r"\bwindows\s+(?:administrator|engineer)\b",
            r"\bdata\s+center\b",
            r"\btelecom(?:munications)?\b",
        ),
    ),
    (
        "IT Support & Helpdesk",
        (
            r"\bhelp\s*desk\b",
            r"\bservice\s*desk\b",
            r"\bdesktop\s+support\b",
            r"\bit\s+support\b",
            r"\btechnical\s+support\b",
            r"\bapplication\s+support\b",
            r"\bit\s+technician\b",
            r"\bfield\s+(?:support|service)\b",
        ),
    ),
    (
        "IT Project & Product Management",
        (
            r"\bproject\s+manager\b",
            r"\bprogram\s+manager\b",
            r"\bproduct\s+manager\b",
            r"\bproduct\s+owner\b",
            r"\bscrum\s+master\b",
            r"\bdelivery\s+manager\b",
            r"\bit\s+manager\b",
            r"\bhead\s+of\s+(?:it|technology|engineering)\b",
            r"\bcto\b",
            r"\bcio\b",
        ),
    ),
    (
        "Business & Systems Analysis",
        (
            r"\bbusiness\s+analyst\b",
            r"\bsystems?\s+analyst\b",
            r"\bfunctional\s+(?:analyst|consultant)\b",
            r"\bsolution(?:s)?\s+architect\b",
            r"\benterprise\s+architect\b",
            r"\bit\s+consultant\b",
            r"\bpresales\b",
            r"\bpre-sales\b",
        ),
    ),
    (
        "Software Development",
        (
            r"\bsoftware\s+(?:engineer|developer|architect|programmer)\b",
            r"\bfull\s*[-]?\s*stack\b",
            r"\bfront\s*[-]?\s*end\b",
            r"\bback\s*[-]?\s*end\b",
            r"\bweb\s+developer\b",
            r"\bmobile\s+(?:developer|engineer)\b",
            r"\b(?:ios|android|flutter)\s+(?:developer|engineer)\b",
            r"\bapplication\s+developer\b",
            r"\b(?:java|python|php|\.net|dotnet|node|react|angular|vue|golang|c#|c\+\+)\s+(?:developer|engineer)\b",
            r"\bprogrammer\b",
            r"\bdeveloper\b",
            r"\bembedded\s+(?:software|engineer)\b",
        ),
    ),
)

# Malaysian Federal Territories (valid as both city and state/territory when no suburb is given)
FEDERAL_TERRITORIES: frozenset[str] = frozenset(
    {
        "Kuala Lumpur",
        "Putrajaya",
        "Labuan",
    }
)

# Canonical Malaysian state / federal territory normalization (no region groups)
STATE_ALIASES: dict[str, str] = {
    # Federal Territories
    "kuala lumpur": "Kuala Lumpur",
    "federal territory of kuala lumpur": "Kuala Lumpur",
    "kuala lumpur federal territory": "Kuala Lumpur",
    "wilayah persekutuan kuala lumpur": "Kuala Lumpur",
    "wilayah persekutuan kl": "Kuala Lumpur",
    "wp kuala lumpur": "Kuala Lumpur",
    "w.p. kuala lumpur": "Kuala Lumpur",
    "wp. kuala lumpur": "Kuala Lumpur",
    "w.p kuala lumpur": "Kuala Lumpur",
    "kl": "Kuala Lumpur",
    "putrajaya": "Putrajaya",
    "federal territory of putrajaya": "Putrajaya",
    "putrajaya federal territory": "Putrajaya",
    "wilayah persekutuan putrajaya": "Putrajaya",
    "wp putrajaya": "Putrajaya",
    "w.p. putrajaya": "Putrajaya",
    "wp. putrajaya": "Putrajaya",
    "w.p putrajaya": "Putrajaya",
    "labuan": "Labuan",
    "federal territory of labuan": "Labuan",
    "labuan federal territory": "Labuan",
    "wilayah persekutuan labuan": "Labuan",
    "wp labuan": "Labuan",
    "w.p. labuan": "Labuan",
    "wp. labuan": "Labuan",
    "w.p labuan": "Labuan",
    # Malaysian States
    "selangor": "Selangor",
    "selangor darul ehsan": "Selangor",
    "penang": "Penang",
    "pulau pinang": "Penang",
    "p. pinang": "Penang",
    "johor": "Johor",
    "johore": "Johor",
    "johor darul ta'zim": "Johor",
    "johor darul takzim": "Johor",
    "perak": "Perak",
    "perak darul ridzuan": "Perak",
    "melaka": "Melaka",
    "malacca": "Melaka",
    "negeri sembilan": "Negeri Sembilan",
    "negeri sembilan darul khusus": "Negeri Sembilan",
    "n. sembilan": "Negeri Sembilan",
    "pahang": "Pahang",
    "pahang darul makmur": "Pahang",
    "kedah": "Kedah",
    "kedah darul aman": "Kedah",
    "kelantan": "Kelantan",
    "kelantan darul naim": "Kelantan",
    "terengganu": "Terengganu",
    "terengganu darul iman": "Terengganu",
    "trengganu": "Terengganu",
    "perlis": "Perlis",
    "perlis indera kayangan": "Perlis",
    "sabah": "Sabah",
    "sarawak": "Sarawak",
}

# Spelling variants and abbreviations normalized to canonical city/suburb names
CITY_ALIASES: dict[str, str] = {
    "kl": "Kuala Lumpur",
    "wp kuala lumpur": "Kuala Lumpur",
    "w.p. kuala lumpur": "Kuala Lumpur",
    "wp. kuala lumpur": "Kuala Lumpur",
    "w.p kuala lumpur": "Kuala Lumpur",
    "wilayah persekutuan kuala lumpur": "Kuala Lumpur",
    "wilayah persekutuan kl": "Kuala Lumpur",
    "federal territory of kuala lumpur": "Kuala Lumpur",
    "kuala lumpur federal territory": "Kuala Lumpur",
    "putrajaya federal territory": "Putrajaya",
    "federal territory of putrajaya": "Putrajaya",
    "wilayah persekutuan putrajaya": "Putrajaya",
    "wp putrajaya": "Putrajaya",
    "w.p. putrajaya": "Putrajaya",
    "wp. putrajaya": "Putrajaya",
    "w.p putrajaya": "Putrajaya",
    "labuan federal territory": "Labuan",
    "federal territory of labuan": "Labuan",
    "wilayah persekutuan labuan": "Labuan",
    "wp labuan": "Labuan",
    "w.p. labuan": "Labuan",
    "wp. labuan": "Labuan",
    "w.p labuan": "Labuan",
    "pj": "Petaling Jaya",
    "jb": "Johor Bahru",
    "johor baharu": "Johor Bahru",
    "georgetown": "George Town",
    "prai": "Perai",
    "kk": "Kota Kinabalu",
    "malacca": "Melaka",
}

# Known Malaysian cities and suburbs mapped to their Malaysian state or Federal Territory
CITY_TO_STATE: dict[str, str] = {
    # Kuala Lumpur (Federal Territory)
    "kuala lumpur": "Kuala Lumpur",
    "kuala lumpur city centre": "Kuala Lumpur",
    "kl sentral": "Kuala Lumpur",
    "klcc": "Kuala Lumpur",
    "kl eco city": "Kuala Lumpur",
    "bangsar": "Kuala Lumpur",
    "bangsar south": "Kuala Lumpur",
    "mid valley": "Kuala Lumpur",
    "mid valley city": "Kuala Lumpur",
    "bukit bintang": "Kuala Lumpur",
    "mont kiara": "Kuala Lumpur",
    "damansara heights": "Kuala Lumpur",
    "kepong": "Kuala Lumpur",
    "setapak": "Kuala Lumpur",
    "wangsa maju": "Kuala Lumpur",
    "bukit jalil": "Kuala Lumpur",
    "cheras": "Kuala Lumpur",
    "sentul": "Kuala Lumpur",
    "sri petaling": "Kuala Lumpur",
    "sungai besi": "Kuala Lumpur",
    "setiawangsa": "Kuala Lumpur",
    "taman desa": "Kuala Lumpur",
    "taman wilayah": "Kuala Lumpur",
    "taman tun dr ismail": "Kuala Lumpur",
    "ttdi": "Kuala Lumpur",
    "desa parkcity": "Kuala Lumpur",
    "desaparkcity": "Kuala Lumpur",
    "old klang road": "Kuala Lumpur",
    "jalan ipoh": "Kuala Lumpur",
    "tun razak exchange": "Kuala Lumpur",
    "trx": "Kuala Lumpur",
    "bandar malaysia": "Kuala Lumpur",
    "kampung malaysia raya": "Kuala Lumpur",
    # Putrajaya & Labuan (Federal Territories)
    "putrajaya": "Putrajaya",
    "labuan": "Labuan",
    # Selangor
    "petaling jaya": "Selangor",
    "damansara": "Selangor",
    "kota damansara": "Selangor",
    "mutiara damansara": "Selangor",
    "damansara perdana": "Selangor",
    "damansara utama": "Selangor",
    "damansara jaya": "Selangor",
    "bandar utama": "Selangor",
    "ara damansara": "Selangor",
    "tropicana": "Selangor",
    "kelana jaya": "Selangor",
    "subang jaya": "Selangor",
    "subang": "Selangor",
    "sunway": "Selangor",
    "bandar sunway": "Selangor",
    "usj": "Selangor",
    "putra heights": "Selangor",
    "shah alam": "Selangor",
    "glenmarie": "Selangor",
    "setia alam": "Selangor",
    "kota kemuning": "Selangor",
    "bukit jelutong": "Selangor",
    "cyberjaya": "Selangor",
    "puchong": "Selangor",
    "bandar puteri puchong": "Selangor",
    "pulau meranti": "Selangor",
    "seri kembangan": "Selangor",
    "balakong": "Selangor",
    "kajang": "Selangor",
    "semenyih": "Selangor",
    "bangi": "Selangor",
    "bandar baru bangi": "Selangor",
    "klang": "Selangor",
    "port klang": "Selangor",
    "bandar botanic": "Selangor",
    "bukit tinggi": "Selangor",
    "ampang": "Selangor",
    "selayang": "Selangor",
    "rawang": "Selangor",
    "sepang": "Selangor",
    "klia": "Selangor",
    "sungai buloh": "Selangor",
    "puncak alam": "Selangor",
    # Penang
    "george town": "Penang",
    "bayan lepas": "Penang",
    "bayan baru": "Penang",
    "batu maung": "Penang",
    "batu ferringhi": "Penang",
    "gelugor": "Penang",
    "tanjung tokong": "Penang",
    "butterworth": "Penang",
    "perai": "Penang",
    "bukit mertajam": "Penang",
    "batu kawan": "Penang",
    "simpang ampat": "Penang",
    "juru": "Penang",
    "seberang perai": "Penang",
    "taman pulau pinang": "Penang",
    # Perak
    "ipoh": "Perak",
    "taiping": "Perak",
    "seri manjung": "Perak",
    "sitiawan": "Perak",
    "kampar": "Perak",
    "teluk intan": "Perak",
    # Kedah
    "kulim": "Kedah",
    "kulim hi-tech park": "Kedah",
    "alor setar": "Kedah",
    "sungai petani": "Kedah",
    "gurun": "Kedah",
    "langkawi": "Kedah",
    "jitra": "Kedah",
    # Perlis
    "kangar": "Perlis",
    "arau": "Perlis",
    # Johor
    "johor bahru": "Johor",
    "iskandar puteri": "Johor",
    "nusajaya": "Johor",
    "medini": "Johor",
    "gelang patah": "Johor",
    "skudai": "Johor",
    "tebrau": "Johor",
    "plentong": "Johor",
    "mount austin": "Johor",
    "senai": "Johor",
    "pasir gudang": "Johor",
    "tanjung langsat": "Johor",
    "pengerang": "Johor",
    "kulai": "Johor",
    "sedenak": "Johor",
    "kota tinggi": "Johor",
    "pontian": "Johor",
    "batu pahat": "Johor",
    "bandar banang jaya": "Johor",
    "muar": "Johor",
    "tangkak": "Johor",
    "kluang": "Johor",
    "segamat": "Johor",
    "mersing": "Johor",
    # Melaka
    "melaka": "Melaka",
    "ayer keroh": "Melaka",
    "alor gajah": "Melaka",
    "jasin": "Melaka",
    "batu berendam": "Melaka",
    # Negeri Sembilan
    "seremban": "Negeri Sembilan",
    "nilai": "Negeri Sembilan",
    "port dickson": "Negeri Sembilan",
    "sendayan": "Negeri Sembilan",
    "senawang": "Negeri Sembilan",
    # Pahang
    "kuantan": "Pahang",
    "gebeng": "Pahang",
    "temerloh": "Pahang",
    "bentong": "Pahang",
    # Kelantan
    "kota bharu": "Kelantan",
    "pengkalan chepa": "Kelantan",
    # Terengganu
    "kuala terengganu": "Terengganu",
    "kemaman": "Terengganu",
    "kerteh": "Terengganu",
    "dungun": "Terengganu",
    # Sabah
    "kota kinabalu": "Sabah",
    "penampang": "Sabah",
    "sandakan": "Sabah",
    "tawau": "Sabah",
    "lahad datu": "Sabah",
    # Sarawak
    "kuching": "Sarawak",
    "kota samarahan": "Sarawak",
    "miri": "Sarawak",
    "sibu": "Sarawak",
    "bintulu": "Sarawak",
}

# Country and broad region labels excluded from city/suburb or state outputs
IGNORED_LOCATION_PARTS: frozenset[str] = frozenset(
    {
        "malaysia",
        "my",
        "msia",
        "m'sia",
        "klang valley",
        "lembah klang",
        "northern",
        "northern region",
        "southern",
        "southern region",
        "central",
        "central region",
        "east coast",
        "east coast region",
        "east malaysia",
        "west malaysia",
        "peninsular malaysia",
        "borneo",
        "nationwide",
        "all states",
    }
)

BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)show\s+(?:more|less)"),
    re.compile(r"(?i)apply\s+(?:now|on\s+company\s+site)"),
    re.compile(r"(?i)report\s+this\s+job(?:\s+advert)?"),
    re.compile(r"(?i)your\s+application\s+will\s+include\s+the\s+following\s+questions:?.*$", re.DOTALL),
    re.compile(r"(?i)be\s+careful\s+don'?t\s+provide\s+your\s+bank\s+or\s+credit\s+card\s+details.*$", re.DOTALL),
)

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



# ---------------------------------------------------------------------------
# 2.1 Clean & Deduplicate Data
# ---------------------------------------------------------------------------


def normalize_whitespace(text: str | None) -> str:
    """Collapse internal whitespace and strip leading/trailing spaces."""
    if not text:
        return ""
    return " ".join(text.split())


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


def fetch_unprocessed_raw_postings(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Load all unprocessed rows from raw_postings ordered chronologically."""
    query = """
        SELECT raw_posting_id, source, source_posting_id, url, scraped_at, raw_json
        FROM raw_postings
        WHERE COALESCE(processed, FALSE) = FALSE
        ORDER BY scraped_at ASC NULLS LAST, raw_posting_id ASC;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()

    records: list[dict[str, Any]] = []
    for raw_posting_id, source, source_posting_id, url, scraped_at, raw_json in rows:
        if isinstance(raw_json, str):
            try:
                payload = json.loads(raw_json)
            except json.JSONDecodeError:
                payload = {}
        elif isinstance(raw_json, dict):
            payload = raw_json
        else:
            payload = {}

        records.append(
            {
                "raw_posting_id": raw_posting_id,
                "source": (source or "").strip().lower(),
                "source_posting_id": (source_posting_id or "").strip(),
                "url": (url or "").strip(),
                "scraped_at": scraped_at,
                "raw_json": payload,
            }
        )
    return records


def get_existing_portal_posting_map(conn: psycopg.Connection) -> dict[tuple[str, str], int]:
    """Return mapping of (source, source_posting_id) -> posting_id already in postings_fact."""
    query = """
        SELECT LOWER(rp.source), rp.source_posting_id, pf.posting_id
        FROM postings_fact pf
        JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
        WHERE rp.source_posting_id IS NOT NULL;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        return {(row[0], row[1]): row[2] for row in cur.fetchall()}


# ---------------------------------------------------------------------------
# 2.2 Extract Skills & Entities (Regex + spaCy NLP)
# ---------------------------------------------------------------------------


class SkillExtractor:
    """Extracts curated ICT skills using regex rules and spaCy NLP tokenization."""

    def __init__(self, taxonomy: tuple[SkillSpec, ...] = SKILL_TAXONOMY) -> None:
        self.taxonomy = taxonomy
        self.spec_by_name: dict[str, SkillSpec] = {spec.skill_name: spec for spec in taxonomy}
        self._compiled_regex: list[tuple[SkillSpec, list[re.Pattern[str]]]] = []
        for spec in taxonomy:
            flags = 0 if spec.case_sensitive_regex else re.IGNORECASE
            compiled = [re.compile(pat, flags) for pat in spec.regex_patterns]
            self._compiled_regex.append((spec, compiled))

        self.nlp = None
        self.phrase_matcher = None
        self._init_spacy()

    def _init_spacy(self) -> None:
        if spacy is None or PhraseMatcher is None:
            logger.warning("spaCy is not installed; falling back to regex-only skill extraction.")
            return

        try:
            self.nlp = spacy.load(SPACY_MODEL, disable=["ner", "parser"])
            logger.info("Loaded spaCy model '%s' for NLP skill extraction.", SPACY_MODEL)
        except OSError:
            self.nlp = spacy.blank("en")
            logger.warning(
                "spaCy model '%s' not found; using spacy.blank('en') tokenizer.",
                SPACY_MODEL,
            )

        self.phrase_matcher = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        for spec in self.taxonomy:
            if not spec.nlp_phrases:
                continue
            patterns = [self.nlp.make_doc(phrase) for phrase in spec.nlp_phrases]
            self.phrase_matcher.add(spec.skill_name, patterns)

    def extract(self, text: str) -> list[ExtractedSkill]:
        """Run both regex and spaCy NLP matchers and merge skill confidences."""
        if not text:
            return []

        regex_hits: set[str] = set()
        for spec, patterns in self._compiled_regex:
            if any(pattern.search(text) for pattern in patterns):
                regex_hits.add(spec.skill_name)

        nlp_hits: set[str] = set()
        if self.nlp is not None and self.phrase_matcher is not None:
            doc = self.nlp(text[:100_000])
            for match_id, _start, _end in self.phrase_matcher(doc):
                skill_name = self.nlp.vocab.strings[match_id]
                nlp_hits.add(skill_name)

            # Secondary lemma pass when a lemmatizer pipeline component is available
            if "lemmatizer" in self.nlp.pipe_names:
                lemmas_text = " ".join(
                    token.lemma_.lower()
                    for token in doc
                    if not token.is_space and token.lemma_
                )
                if lemmas_text:
                    lemma_doc = self.nlp.make_doc(lemmas_text)
                    for match_id, _start, _end in self.phrase_matcher(lemma_doc):
                        skill_name = self.nlp.vocab.strings[match_id]
                        nlp_hits.add(skill_name)

        results: list[ExtractedSkill] = []
        for skill_name in sorted(regex_hits | nlp_hits):
            spec = self.spec_by_name[skill_name]
            in_regex = skill_name in regex_hits
            in_nlp = skill_name in nlp_hits

            if in_regex and in_nlp:
                confidence = Decimal("0.98")
                method = "nlp"
            elif in_regex:
                confidence = Decimal("0.92")
                method = "regex"
            else:
                confidence = Decimal("0.85")
                method = "nlp"

            results.append(
                ExtractedSkill(
                    skill_name=spec.skill_name[:100],
                    skill_category=spec.skill_category[:50],
                    taxonomy_code=spec.taxonomy_code[:30],
                    confidence_score=confidence,
                    extraction_method=method[:20],
                )
            )

        return results


# ---------------------------------------------------------------------------
# 2.3 Normalize Attributes & Metadata
# ---------------------------------------------------------------------------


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


def map_role_category(
    title: str | None,
    payload: dict[str, Any],
) -> str:
    """Map raw job title and portal classifications to a standard ICT role category."""
    clean_title = normalize_whitespace(title)
    for category, patterns in ROLE_CATEGORY_RULES:
        if clean_title and any(re.search(pat, clean_title, re.IGNORECASE) for pat in patterns):
            return category[:60]

    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    secondary_parts = [
        payload.get("subclassification"),
        payload.get("classification"),
        " ".join(payload.get("classifications") or [])
        if isinstance(payload.get("classifications"), list)
        else None,
        criteria.get("Job function"),
        criteria.get("Subclassification"),
        criteria.get("Classification"),
    ]
    secondary_text = normalize_whitespace(" ".join(str(p) for p in secondary_parts if p))
    for category, patterns in ROLE_CATEGORY_RULES:
        if secondary_text and any(
            re.search(pat, secondary_text, re.IGNORECASE) for pat in patterns
        ):
            return category[:60]

    return "IT & Technology (Other)"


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

    range_pattern = re.compile(
        r"(?:RM|MYR|\$)\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*"
        r"(?:-|–|—|to)\s*"
        r"(?:RM|MYR|\$)?\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?"
        r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
        re.IGNORECASE,
    )
    single_pattern = re.compile(
        r"(up\s+to|from|starting\s+from|min(?:imum)?|max(?:imum)?)?\s*"
        r"(?:RM|MYR)\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*(\+)?"
        r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
        re.IGNORECASE,
    )

    for candidate in candidates:
        if not candidate:
            continue
        text = str(candidate)

        match = range_pattern.search(text)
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

        single = single_pattern.search(text)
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


def normalize_seniority_level(
    title: str | None,
    payload: dict[str, Any],
    clean_text: str,
) -> str:
    """Normalize seniority level to standard buckets (Intern, Junior, Mid, Senior, Lead, Manager, Executive)."""
    clean_title = normalize_whitespace(title)

    title_rules: tuple[tuple[str, str], ...] = (
        ("Intern", r"\b(?:intern|internship|trainee|apprentice|protege|protégé)\b"),
        ("Executive", r"\b(?:cto|cio|ciso|vp|vice\s+president|chief\s+\w+\s+officer|director|head\s+of)\b"),
        ("Manager", r"\b(?:manager|mgr)\b"),
        ("Lead", r"\b(?:lead|principal|staff\s+engineer|architect|tech\s+lead|team\s+lead)\b"),
        ("Senior", r"\b(?:senior|sr\.?|specialist|expert)\b"),
        ("Junior", r"\b(?:junior|jr\.?|entry[- ]level|fresh\s+grad(?:uate)?|graduate|associate)\b"),
        ("Mid", r"\b(?:mid[- ]?level|intermediate|executive)\b"),
    )
    for level, pattern in title_rules:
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
    exp_match = re.search(r"\b(\d{1,2})\s*(?:\+|to|-|–)?\s*(?:\d{1,2})?\s*years?\s+(?:of\s+)?experience\b", clean_text, re.IGNORECASE)
    if exp_match:
        years = int(exp_match.group(1))
        if years <= 2:
            return "Junior"
        if years <= 4:
            return "Mid"
        return "Senior"

    return "Mid"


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


_LOCATION_ARRANGEMENT_PAREN_RE = re.compile(
    r"\(\s*(?:on[- ]?site|hybrid|remote|work\s+from\s+home|wfh|wfo)\s*\)",
    re.IGNORECASE,
)
_GENERIC_LOCALITY_PREFIXES: frozenset[str] = frozenset(
    {
        "taman",
        "bandar",
        "kampung",
        "kg",
        "jalan",
        "jln",
        "bukit",
        "sungai",
        "sg",
        "pulau",
        "kota",
        "seri",
        "sri",
        "lembah",
        "medan",
        "desa",
        "persiaran",
        "lebuh",
    }
)
_SORTED_STATE_SUFFIX_ALIASES: tuple[tuple[str, str], ...] = tuple(
    sorted(
        ((alias, canonical) for alias, canonical in STATE_ALIASES.items() if len(alias) >= 4),
        key=lambda item: len(item[0]),
        reverse=True,
    )
)


def _strip_location_noise(raw: str | None) -> str:
    text = normalize_whitespace(raw)
    if not text:
        return ""
    text = _LOCATION_ARRANGEMENT_PAREN_RE.sub(" ", text)
    return normalize_whitespace(text).strip(" ,/|•-–—")


def _normalize_malaysian_state(raw: str | None) -> str | None:
    cleaned = _strip_location_noise(raw)
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower in STATE_ALIASES:
        return STATE_ALIASES[lower]

    stripped = re.sub(r"^(?:state\s+of|negeri)\s+", "", lower).strip()
    if stripped in STATE_ALIASES:
        return STATE_ALIASES[stripped]

    if "federal territory" in lower or "wilayah persekutuan" in lower or re.search(r"\bw\.?p\.?\b", lower):
        if "kuala lumpur" in lower:
            return "Kuala Lumpur"
        if "putrajaya" in lower:
            return "Putrajaya"
        if "labuan" in lower:
            return "Labuan"

    return None


def _normalize_city_or_suburb(raw: str | None) -> str:
    cleaned = _strip_location_noise(raw)
    if not cleaned:
        return ""
    cleaned = re.sub(r"(?i)^(?:greater|daerah)\s+", "", cleaned).strip()
    cleaned = re.sub(r"(?i)\s+(?:metropolitan\s+area|metro\s+area|district)$", "", cleaned).strip()
    cleaned = normalize_whitespace(cleaned)
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if lower in CITY_ALIASES:
        return CITY_ALIASES[lower]
    return cleaned


def _is_non_city_state_only(name: str) -> bool:
    """Return True if name is a state name that is not itself a city/federal territory."""
    state = _normalize_malaysian_state(name)
    if state is None:
        return False
    if state in FEDERAL_TERRITORIES or state == "Melaka":
        return False
    return name.lower() not in CITY_TO_STATE


def _parse_location_text(raw_text: str | None) -> tuple[str | None, str | None]:
    """Extract (city/suburb, Malaysian state/federal territory) from a portal location string."""
    cleaned_text = _strip_location_noise(raw_text)
    if not cleaned_text:
        return None, None

    raw_parts = [
        normalize_whitespace(part)
        for part in re.split(r"[,/|•]|\s+[-–—]\s+", cleaned_text)
    ]
    parts = [
        part
        for part in raw_parts
        if part and part.lower() not in IGNORED_LOCATION_PARTS and part.lower() != "remote"
    ]
    if not parts:
        return None, None

    if len(parts) >= 2:
        state_idx: int | None = None
        resolved_state: str | None = None
        for idx in range(len(parts) - 1, -1, -1):
            st = _normalize_malaysian_state(parts[idx])
            if st is not None:
                state_idx = idx
                resolved_state = st
                break

        if resolved_state is not None and state_idx is not None:
            other_parts = parts[:state_idx] + parts[state_idx + 1 :]
            for candidate_raw in other_parts:
                candidate_city = _normalize_city_or_suburb(candidate_raw)
                if (
                    not candidate_city
                    or candidate_city.lower() in IGNORED_LOCATION_PARTS
                    or candidate_city.lower() == "remote"
                ):
                    continue
                if _is_non_city_state_only(candidate_city):
                    continue
                return candidate_city, resolved_state

            if resolved_state in FEDERAL_TERRITORIES:
                return resolved_state, resolved_state
            return None, resolved_state

        city_only = _normalize_city_or_suburb(parts[0])
        if city_only and city_only.lower() not in IGNORED_LOCATION_PARTS:
            return city_only, CITY_TO_STATE.get(city_only.lower())
        return None, None

    single_raw = parts[0]
    direct_state = _normalize_malaysian_state(single_raw)
    if direct_state is not None:
        if direct_state in FEDERAL_TERRITORIES:
            return direct_state, direct_state
        return None, direct_state

    single_clean = _normalize_city_or_suburb(single_raw)
    if not single_clean or single_clean.lower() in IGNORED_LOCATION_PARTS or single_clean.lower() == "remote":
        return None, None

    inferred_state = CITY_TO_STATE.get(single_clean.lower())
    if inferred_state is not None:
        return single_clean, inferred_state

    cleaned_as_state = _normalize_malaysian_state(single_clean)
    if cleaned_as_state is not None:
        if cleaned_as_state in FEDERAL_TERRITORIES:
            return cleaned_as_state, cleaned_as_state
        return None, cleaned_as_state

    # Handle unseparated "<city/suburb> <state>" strings without splitting compound place names
    for alias, canonical_state in _SORTED_STATE_SUFFIX_ALIASES:
        suffix_match = re.search(rf"\s+{re.escape(alias)}$", single_clean, re.IGNORECASE)
        if suffix_match:
            prefix_city = _normalize_city_or_suburb(single_clean[: suffix_match.start()])
            if (
                prefix_city
                and prefix_city.lower() not in IGNORED_LOCATION_PARTS
                and prefix_city.lower() not in _GENERIC_LOCALITY_PREFIXES
                and not _is_non_city_state_only(prefix_city)
            ):
                return prefix_city, canonical_state

    return single_clean, None


def normalize_location(payload: dict[str, Any]) -> tuple[str, str]:
    """Map portal location metadata to (city/suburb, Malaysian state/federal territory)."""
    city: str | None = None
    state: str | None = None

    # 1. JobStreet structured location: gfj_location.suburb and gfj_location.state
    gfj = payload.get("gfj_location") if isinstance(payload.get("gfj_location"), dict) else {}
    if gfj:
        gfj_state_raw = gfj.get("state")
        if gfj_state_raw is not None:
            state = _normalize_malaysian_state(str(gfj_state_raw))

        gfj_suburb_raw = gfj.get("suburb")
        if gfj_suburb_raw is not None:
            suburb_clean = _normalize_city_or_suburb(str(gfj_suburb_raw))
            if (
                suburb_clean
                and suburb_clean.lower() not in IGNORED_LOCATION_PARTS
                and suburb_clean.lower() != "remote"
            ):
                if _is_non_city_state_only(suburb_clean):
                    state = state or _normalize_malaysian_state(suburb_clean)
                else:
                    city = suburb_clean
                    if state is None:
                        state = CITY_TO_STATE.get(city.lower())

        if city and state:
            return city[:60], state[:60]

    # 2. LinkedIn criteria.location (with fallback to top-level location when needed)
    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    criteria_location = ""
    for key, val in criteria.items():
        if isinstance(key, str) and key.strip().lower() == "location" and val:
            criteria_location = normalize_whitespace(str(val))
            break

    top_location = normalize_whitespace(str(payload.get("location") or ""))

    for loc_text in (criteria_location, top_location):
        if not loc_text:
            continue
        parsed_city, parsed_state = _parse_location_text(loc_text)
        if city is None and parsed_city:
            city = parsed_city
        if state is None and parsed_state:
            state = parsed_state
        if city and state:
            return city[:60], state[:60]

    if city and not state:
        state = CITY_TO_STATE.get(city.lower())
        if state is None:
            ft_state = _normalize_malaysian_state(city)
            if ft_state in FEDERAL_TERRITORIES:
                city, state = ft_state, ft_state

    if state and not city:
        city = state if state in FEDERAL_TERRITORIES else "Unknown"

    if city and state:
        return city[:60], state[:60]

    if city:
        return city[:60], "Unknown"

    work_arrangements = payload.get("work_arrangements") or []
    arrangements_text = " ".join(str(x).lower() for x in work_arrangements)
    crit_arrangement = str(
        criteria.get("Work arrangement") or criteria.get("work_arrangement") or ""
    ).lower()
    combined_raw = f"{criteria_location} {top_location} {arrangements_text} {crit_arrangement}".lower()
    if "remote" in combined_raw:
        return "Remote", "Remote"

    return "Unknown", "Unknown"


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

    if any(tok in listed_text for tok in ("just now", "today", "hour", "minute", "second")) or re.search(
        r"\b\d+\s*[hm]\s*ago\b", listed_text
    ):
        return collected_date
    if "yesterday" in listed_text:
        return collected_date - timedelta(days=1)

    rel_match = re.search(
        r"(\d+)\+?\s*(d|day|days|w|wk|week|weeks|mo|mth|month|months)",
        listed_text,
    )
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


# ---------------------------------------------------------------------------
# 2.4 Load Structured Analytics
# ---------------------------------------------------------------------------


def ensure_companies_schema(conn: psycopg.Connection) -> None:
    """Ensure companies dimension table and postings_fact.company_id column exist."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.companies');")
        has_companies = cur.fetchone()[0] is not None
        if not has_companies:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    company_id SERIAL PRIMARY KEY,
                    company_name VARCHAR(200) NOT NULL UNIQUE
                );
                """
            )

        cur.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'postings_fact'
              AND column_name = 'company_id';
            """
        )
        has_company_id_col = cur.fetchone() is not None
        if not has_company_id_col:
            cur.execute(
                """
                ALTER TABLE postings_fact
                ADD COLUMN IF NOT EXISTS company_id INTEGER REFERENCES companies(company_id);
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_postings_fact_company
                ON postings_fact (company_id);
                """
            )
    conn.commit()


class AnalyticsLoader:
    """Handles dimension lookups/inserts and fact loading in PostgreSQL."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self._company_cache: dict[str, int] = {}
        self._location_cache: dict[tuple[str, str], int] = {}
        self._role_cache: dict[str, int] = {}
        self._skill_cache: dict[str, int] = {}

    def get_or_create_company(self, company_name: str) -> int:
        name = (normalize_company_name(company_name) or "Unknown")[:200]
        cache_key = name.lower()
        if cache_key in self._company_cache:
            return self._company_cache[cache_key]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT company_id
                FROM companies
                WHERE LOWER(company_name) = LOWER(%s)
                LIMIT 1;
                """,
                (name,),
            )
            row = cur.fetchone()
            if row:
                company_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO companies (company_name)
                    VALUES (%s)
                    RETURNING company_id;
                    """,
                    (name,),
                )
                company_id = int(cur.fetchone()[0])

        self._company_cache[cache_key] = company_id
        return company_id

    def get_or_create_location(self, city: str, state: str) -> int:
        key = (city[:60], state[:60])
        if key in self._location_cache:
            return self._location_cache[key]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT location_id
                FROM locations
                WHERE city = %s AND state = %s
                LIMIT 1;
                """,
                key,
            )
            row = cur.fetchone()
            if row:
                location_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO locations (city, state)
                    VALUES (%s, %s)
                    RETURNING location_id;
                    """,
                    key,
                )
                location_id = int(cur.fetchone()[0])

        self._location_cache[key] = location_id
        return location_id

    def get_or_create_role_category(self, role_category_name: str) -> int:
        name = role_category_name[:60]
        if name in self._role_cache:
            return self._role_cache[name]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT role_category_id
                FROM role_categories
                WHERE role_category_name = %s
                LIMIT 1;
                """,
                (name,),
            )
            row = cur.fetchone()
            if row:
                role_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO role_categories (role_category_name)
                    VALUES (%s)
                    RETURNING role_category_id;
                    """,
                    (name,),
                )
                role_id = int(cur.fetchone()[0])

        self._role_cache[name] = role_id
        return role_id

    def get_or_create_skill(self, skill: ExtractedSkill) -> int:
        if skill.skill_name in self._skill_cache:
            return self._skill_cache[skill.skill_name]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT skill_id
                FROM skills
                WHERE skill_name = %s
                LIMIT 1;
                """,
                (skill.skill_name,),
            )
            row = cur.fetchone()
            if row:
                skill_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO skills (skill_name, skill_category, taxonomy_code)
                    VALUES (%s, %s, %s)
                    RETURNING skill_id;
                    """,
                    (skill.skill_name, skill.skill_category, skill.taxonomy_code),
                )
                skill_id = int(cur.fetchone()[0])

        self._skill_cache[skill.skill_name] = skill_id
        return skill_id

    def insert_posting_fact(
        self,
        *,
        raw_posting_id: int,
        company_id: int,
        role_category_id: int,
        location_id: int,
        job_title: str,
        seniority_level: str,
        employment_type: str,
        salary_min: Decimal | None,
        salary_max: Decimal | None,
        posted_date: date | None,
        collected_date: date,
        is_active: bool,
    ) -> int:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO postings_fact (
                    raw_posting_id,
                    company_id,
                    role_category_id,
                    location_id,
                    job_title,
                    seniority_level,
                    employment_type,
                    salary_min,
                    salary_max,
                    posted_date,
                    collected_date,
                    is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING posting_id;
                """,
                (
                    raw_posting_id,
                    company_id,
                    role_category_id,
                    location_id,
                    job_title[:200],
                    seniority_level[:30],
                    employment_type[:30],
                    salary_min,
                    salary_max,
                    posted_date,
                    collected_date,
                    is_active,
                ),
            )
            return int(cur.fetchone()[0])

    def update_existing_posting_status(
        self,
        posting_id: int,
        collected_date: date,
        is_active: bool,
        company_id: int | None = None,
    ) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE postings_fact
                SET collected_date = GREATEST(collected_date, %s),
                    is_active = %s,
                    company_id = COALESCE(company_id, %s)
                WHERE posting_id = %s;
                """,
                (collected_date, is_active, company_id, posting_id),
            )

    def insert_posting_skills(
        self,
        posting_id: int,
        skills: list[ExtractedSkill],
    ) -> None:
        if not skills:
            return
        rows = [
            (
                posting_id,
                self.get_or_create_skill(skill),
                skill.confidence_score,
                skill.extraction_method,
            )
            for skill in skills
        ]
        with self.conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO posting_skills (
                    posting_id,
                    skill_id,
                    confidence_score,
                    extraction_method
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (posting_id, skill_id) DO UPDATE
                SET confidence_score = GREATEST(
                        COALESCE(posting_skills.confidence_score, 0),
                        EXCLUDED.confidence_score
                    ),
                    extraction_method = EXCLUDED.extraction_method;
                """,
                rows,
            )

    def mark_raw_processed(self, raw_posting_id: int) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE raw_postings
                SET processed = TRUE
                WHERE raw_posting_id = %s;
                """,
                (raw_posting_id,),
            )


# ---------------------------------------------------------------------------
# Main ETL orchestration
# ---------------------------------------------------------------------------


def process_raw_postings(
    dsn: str | None = None,
    *,
    reprocess_unloaded: bool = False,
) -> dict[str, int]:
    """Run sub-processes 2.1 through 2.4 over all unprocessed raw_postings records."""
    stats = {
        "fetched": 0,
        "loaded": 0,
        "duplicates_skipped": 0,
        "skills_linked": 0,
        "failed": 0,
    }

    extractor = SkillExtractor()

    with psycopg.connect(dsn or load_db_dsn()) as conn:
        ensure_companies_schema(conn)
        if reprocess_unloaded:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE raw_postings rp
                    SET processed = FALSE
                    WHERE processed = TRUE
                      AND NOT EXISTS (
                          SELECT 1
                          FROM postings_fact pf
                          JOIN raw_postings pf_rp ON pf_rp.raw_posting_id = pf.raw_posting_id
                          WHERE pf.raw_posting_id = rp.raw_posting_id
                             OR (
                                 LOWER(pf_rp.source) = LOWER(rp.source)
                                 AND pf_rp.source_posting_id = rp.source_posting_id
                             )
                      );
                    """
                )
            conn.commit()

        raw_records = fetch_unprocessed_raw_postings(conn)
        stats["fetched"] = len(raw_records)
        if not raw_records:
            logger.info("No unprocessed records found in raw_postings.")
            return stats

        existing_portal_map = get_existing_portal_posting_map(conn)
        loader = AnalyticsLoader(conn)

        for record in raw_records:
            raw_posting_id = record["raw_posting_id"]
            source = record["source"]
            source_posting_id = record["source_posting_id"]
            scraped_at: datetime | None = record["scraped_at"]
            payload: dict[str, Any] = record["raw_json"]

            collected_date = scraped_at.date() if isinstance(scraped_at, datetime) else date.today()
            is_active = determine_is_active(payload, scraped_at)
            portal_key = (source, source_posting_id) if source_posting_id else None

            try:
                company_name = extract_company_name(payload)

                # 2.1 Deduplicate by unique portal posting ID
                if portal_key and portal_key in existing_portal_map:
                    company_id = loader.get_or_create_company(company_name)
                    loader.update_existing_posting_status(
                        posting_id=existing_portal_map[portal_key],
                        collected_date=collected_date,
                        is_active=is_active,
                        company_id=company_id,
                    )
                    loader.mark_raw_processed(raw_posting_id)
                    conn.commit()
                    stats["duplicates_skipped"] += 1
                    continue

                # 2.1 Clean HTML & boilerplate
                clean_text = build_clean_document_text(payload)
                raw_title = normalize_whitespace(payload.get("title"))

                # 2.2 Extract skills (Regex + spaCy NLP)
                extracted_skills = extractor.extract(clean_text)

                # 2.3 Normalize attributes & metadata
                job_title = normalize_job_title(raw_title) or "Untitled Position"
                role_category_name = map_role_category(job_title, payload)
                salary_min, salary_max = extract_salary_range(payload, clean_text)
                seniority_level = normalize_seniority_level(raw_title, payload, clean_text)
                employment_type = normalize_employment_type(raw_title, payload)
                city, state = normalize_location(payload)
                posted_date = parse_posted_date(payload, collected_date)

                # 2.4 Load dimensions, postings_fact, posting_skills, and flag processed
                company_id = loader.get_or_create_company(company_name)
                location_id = loader.get_or_create_location(city, state)
                role_category_id = loader.get_or_create_role_category(role_category_name)
                posting_id = loader.insert_posting_fact(
                    raw_posting_id=raw_posting_id,
                    company_id=company_id,
                    role_category_id=role_category_id,
                    location_id=location_id,
                    job_title=job_title,
                    seniority_level=seniority_level,
                    employment_type=employment_type,
                    salary_min=salary_min,
                    salary_max=salary_max,
                    posted_date=posted_date,
                    collected_date=collected_date,
                    is_active=is_active,
                )
                loader.insert_posting_skills(posting_id, extracted_skills)
                loader.mark_raw_processed(raw_posting_id)
                conn.commit()

                if portal_key:
                    existing_portal_map[portal_key] = posting_id

                stats["loaded"] += 1
                stats["skills_linked"] += len(extracted_skills)
            except Exception as exc:
                conn.rollback()
                stats["failed"] += 1
                logger.exception(
                    "Failed processing raw_posting_id=%s (%s:%s): %s",
                    raw_posting_id,
                    source,
                    source_posting_id,
                    exc,
                )

    logger.info(
        "Processing complete: fetched=%d loaded=%d duplicates_skipped=%d skills_linked=%d failed=%d",
        stats["fetched"],
        stats["loaded"],
        stats["duplicates_skipped"],
        stats["skills_linked"],
        stats["failed"],
    )
    return stats


def backfill_normalized_job_titles(dsn: str | None = None) -> dict[str, int]:
    """Re-normalize job_title on existing postings_fact rows from raw_postings."""
    stats = {"checked": 0, "updated": 0}
    with psycopg.connect(dsn or load_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.job_title, rp.raw_json->>'title'
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[str, int]] = []
            for posting_id, current_title, raw_title in rows:
                normalized = (normalize_job_title(raw_title) or "Untitled Position")[:200]
                if normalized != current_title:
                    updates.append((normalized, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET job_title = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)
        conn.commit()

    logger.info(
        "Backfill job titles complete: checked=%d updated=%d",
        stats["checked"],
        stats["updated"],
    )
    return stats


def backfill_normalized_locations(dsn: str | None = None) -> dict[str, int]:
    """Re-normalize locations on existing postings_fact rows from raw_postings and prune unused locations."""
    stats = {"checked": 0, "updated": 0, "orphans_deleted": 0}
    with psycopg.connect(dsn or load_db_dsn()) as conn:
        loader = AnalyticsLoader(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.location_id, rp.raw_json
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[int, int]] = []
            for posting_id, current_location_id, raw_json in rows:
                if isinstance(raw_json, str):
                    try:
                        payload = json.loads(raw_json)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(raw_json, dict):
                    payload = raw_json
                else:
                    payload = {}

                city, state = normalize_location(payload)
                new_location_id = loader.get_or_create_location(city, state)
                if new_location_id != current_location_id:
                    updates.append((new_location_id, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET location_id = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)

            cur.execute(
                """
                DELETE FROM locations l
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM postings_fact pf
                    WHERE pf.location_id = l.location_id
                );
                """
            )
            stats["orphans_deleted"] = cur.rowcount or 0
        conn.commit()

    logger.info(
        "Backfill locations complete: checked=%d updated=%d orphans_deleted=%d",
        stats["checked"],
        stats["updated"],
        stats["orphans_deleted"],
    )
    return stats


def backfill_companies(dsn: str | None = None) -> dict[str, int]:
    """Extract companies for existing postings_fact rows from raw_postings and prune unused companies."""
    stats = {"checked": 0, "updated": 0, "orphans_deleted": 0}
    with psycopg.connect(dsn or load_db_dsn()) as conn:
        ensure_companies_schema(conn)
        loader = AnalyticsLoader(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pf.posting_id, pf.company_id, rp.raw_json
                FROM postings_fact pf
                JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
                ORDER BY pf.posting_id ASC;
                """
            )
            rows = cur.fetchall()
            stats["checked"] = len(rows)

            updates: list[tuple[int, int]] = []
            for posting_id, current_company_id, raw_json in rows:
                if isinstance(raw_json, str):
                    try:
                        payload = json.loads(raw_json)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(raw_json, dict):
                    payload = raw_json
                else:
                    payload = {}

                company_name = extract_company_name(payload)
                new_company_id = loader.get_or_create_company(company_name)
                if new_company_id != current_company_id:
                    updates.append((new_company_id, posting_id))

            if updates:
                cur.executemany(
                    """
                    UPDATE postings_fact
                    SET company_id = %s
                    WHERE posting_id = %s;
                    """,
                    updates,
                )
                stats["updated"] = len(updates)

            cur.execute(
                """
                DELETE FROM companies c
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM postings_fact pf
                    WHERE pf.company_id = c.company_id
                );
                """
            )
            stats["orphans_deleted"] = cur.rowcount or 0
        conn.commit()

    logger.info(
        "Backfill companies complete: checked=%d updated=%d orphans_deleted=%d",
        stats["checked"],
        stats["updated"],
        stats["orphans_deleted"],
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Process raw ICT job postings into normalized analytics tables."
    )
    parser.add_argument(
        "--backfill-titles",
        action="store_true",
        help="Re-normalize job_title on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--backfill-locations",
        action="store_true",
        help="Re-normalize location_id on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--backfill-companies",
        action="store_true",
        help="Populate or re-normalize company_id on existing postings_fact rows from raw_postings.",
    )
    parser.add_argument(
        "--reprocess-unloaded",
        action="store_true",
        help="Also process raw_postings marked processed=TRUE that have no postings_fact row.",
    )
    args = parser.parse_args()
    if args.backfill_titles or args.backfill_locations or args.backfill_companies:
        if args.backfill_titles:
            backfill_normalized_job_titles()
        if args.backfill_locations:
            backfill_normalized_locations()
        if args.backfill_companies:
            backfill_companies()
    else:
        process_raw_postings(reprocess_unloaded=args.reprocess_unloaded)


if __name__ == "__main__":
    main()


from __future__ import annotations

import re
from typing import Any

from processing.whitespace import normalize_whitespace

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

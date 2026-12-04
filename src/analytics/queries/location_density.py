from __future__ import annotations

import math
import pandas as pd

from analytics.db import (
    DB_DSN,
    FilterCriteria,
    build_posting_filter_clause,
    build_posting_joins,
    get_connection,
)

# Canonical latitude & longitude coordinates for Malaysian ICT hubs and states
MALAYSIA_CITY_COORDS: dict[str, tuple[float, float]] = {
    "kuala lumpur": (3.1390, 101.6869),
    "kuala lumpur city centre": (3.1579, 101.7116),
    "kl sentral": (3.1340, 101.6861),
    "bangsar": (3.1292, 101.6705),
    "bangsar south": (3.1110, 101.6666),
    "bukit jalil": (3.0583, 101.6917),
    "mont kiara": (3.1687, 101.6512),
    "cheras": (3.1068, 101.7259),
    "taman wilayah": (3.2255, 101.6680),
    "putrajaya": (2.9264, 101.6964),
    "labuan": (5.2831, 115.2308),
    "petaling jaya": (3.1073, 101.6067),
    "cyberjaya": (2.9213, 101.6559),
    "shah alam": (3.0738, 101.5183),
    "subang jaya": (3.0565, 101.5851),
    "puchong": (3.0246, 101.6172),
    "kelana jaya": (3.1041, 101.5952),
    "klang": (3.0449, 101.4456),
    "kajang": (2.9935, 101.7874),
    "seri kembangan": (3.0220, 101.7055),
    "damansara": (3.1387, 101.6169),
    "kota damansara": (3.1502, 101.5945),
    "bayan lepas": (5.2945, 100.2594),
    "george town": (5.4141, 100.3288),
    "simpang ampat": (5.2852, 100.4754),
    "bukit mertajam": (5.3630, 100.4667),
    "butterworth": (5.3991, 100.3638),
    "perai": (5.3847, 100.3908),
    "batu kawan": (5.2587, 100.4362),
    "taman pulau pinang": (5.3800, 100.3100),
    "johor bahru": (1.4927, 103.7414),
    "iskandar puteri": (1.4239, 103.6352),
    "kulai": (1.6561, 103.6032),
    "senai": (1.6006, 103.6446),
    "pasir gudang": (1.4703, 103.9030),
    "batu pahat": (1.8548, 102.9325),
    "muar": (2.0442, 102.5689),
    "ipoh": (4.5975, 101.0901),
    "kulim": (5.3649, 100.5618),
    "alor setar": (6.1248, 100.3678),
    "melaka": (2.1896, 102.2501),
    "ayer keroh": (2.2683, 102.2881),
    "seremban": (2.7258, 101.9424),
    "port dickson": (2.5225, 101.7963),
    "nilai": (2.8180, 101.7972),
    "kuantan": (3.8077, 103.3260),
    "kota bharu": (6.1254, 102.2381),
    "kuala terengganu": (5.3296, 103.1370),
    "kangar": (6.4414, 100.1986),
    "kuching": (1.5533, 110.3592),
    "miri": (4.3995, 113.9914),
    "kota kinabalu": (5.9804, 116.0735),
    "sandakan": (5.8402, 118.1179),
}

MALAYSIA_STATE_COORDS: dict[str, tuple[float, float]] = {
    "Kuala Lumpur": (3.1390, 101.6869),
    "Selangor": (3.0738, 101.5183),
    "Putrajaya": (2.9264, 101.6964),
    "Penang": (5.4141, 100.3288),
    "Johor": (1.4927, 103.7414),
    "Perak": (4.5975, 101.0901),
    "Kedah": (6.1248, 100.3678),
    "Melaka": (2.1896, 102.2501),
    "Negeri Sembilan": (2.7258, 101.9424),
    "Pahang": (3.8077, 103.3260),
    "Kelantan": (6.1254, 102.2381),
    "Terengganu": (5.3296, 103.1370),
    "Perlis": (6.4414, 100.1986),
    "Sarawak": (1.5533, 110.3592),
    "Sabah": (5.9804, 116.0735),
    "Labuan": (5.2831, 115.2308),
}


def resolve_coordinates(city: str, state: str) -> tuple[float, float] | None:
    """Resolve (lat, lon) for a Malaysian city or fall back to its state capital."""
    city_key = (city or "").strip().lower()
    if city_key and city_key != "unknown" and city_key in MALAYSIA_CITY_COORDS:
        return MALAYSIA_CITY_COORDS[city_key]
    if state in MALAYSIA_STATE_COORDS:
        return MALAYSIA_STATE_COORDS[state]
    return None


def fetch_location_posting_density(
    filters: FilterCriteria | None = None,
    dsn: str | None = DB_DSN,
) -> pd.DataFrame:
    """Aggregate posting density by Malaysian city & state with map coordinates."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)

    query = f"""
        SELECT
            COALESCE(l.state, 'Unknown') AS state,
            COALESCE(l.city, 'Unknown') AS city,
            COUNT(pf.posting_id) AS posting_count,
            COUNT(DISTINCT pf.company_id) FILTER (
                WHERE COALESCE(c.company_name, 'Unknown') <> 'Unknown'
            ) AS employer_count,
            ROUND(
                PERCENTILE_CONT(0.50) WITHIN GROUP (
                    ORDER BY (COALESCE(pf.salary_min, pf.salary_max) + COALESCE(pf.salary_max, pf.salary_min)) / 2.0
                )::numeric,
                0
            ) AS median_salary
        FROM postings_fact pf
        {joins_sql}
        {where_sql}
        GROUP BY COALESCE(l.state, 'Unknown'), COALESCE(l.city, 'Unknown')
        ORDER BY posting_count DESC, state ASC, city ASC;
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    cols = ["state", "city", "posting_count", "employer_count", "median_salary"]
    if not rows:
        return pd.DataFrame(columns=[*cols, "location_label", "lat", "lon", "radius_m"])

    records: list[dict[str, object]] = []
    for state, city, posting_count, employer_count, median_salary in rows:
        coords = resolve_coordinates(city, state)
        if city and city != "Unknown" and city != state:
            label = f"{city}, {state}"
        elif state and state != "Unknown":
            label = f"{state}"
        else:
            label = "Unspecified Malaysia"
        cnt = int(posting_count)
        records.append(
            {
                "state": state,
                "city": city,
                "location_label": label,
                "posting_count": cnt,
                "employer_count": int(employer_count or 0),
                "median_salary": float(median_salary) if median_salary is not None else None,
                "lat": coords[0] if coords else None,
                "lon": coords[1] if coords else None,
                "radius_m": int(4000 + math.sqrt(cnt) * 4500),
            }
        )

    return pd.DataFrame(records)

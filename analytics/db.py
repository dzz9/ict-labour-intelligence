from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import make_conninfo

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.ini"


def load_config(config_path: str | Path | None = None) -> configparser.ConfigParser:
    """Load shared project configuration from config.ini."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    parser = configparser.ConfigParser(interpolation=None)
    if path.exists():
        parser.read(path, encoding="utf-8")
    return parser


def load_db_dsn(config_path: str | Path | None = None) -> str:
    """Build PostgreSQL connection string from config.ini [postgresql] (or DATABASE_URL override)."""
    if config_path is None:
        env_dsn = os.getenv("DATABASE_URL")
        if env_dsn:
            return env_dsn

    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    parser = load_config(path)
    section_name = "postgresql" if parser.has_section("postgresql") else "database"
    if not parser.has_section(section_name):
        raise KeyError(f"Missing [postgresql] section in {path}")

    params = {key: val.strip() for key, val in parser.items(section_name) if val.strip()}
    if not params:
        raise ValueError(f"Empty [{section_name}] section in {path}")
    return make_conninfo(**params)


def _default_db_dsn() -> str | None:
    try:
        return load_db_dsn()
    except (FileNotFoundError, KeyError, ValueError):
        return None


DB_DSN: str | None = _default_db_dsn()


@dataclass(frozen=True)
class FilterCriteria:
    """Immutable filter criteria captured from sidebar controls."""

    salary_min: float | None = None
    salary_max: float | None = None
    include_undisclosed_salary: bool = True
    role_categories: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    experience_levels: tuple[str, ...] = ()
    employment_types: tuple[str, ...] = ()
    companies: tuple[str, ...] = ()
    required_skills: tuple[str, ...] = ()
    active_only: bool = False


def get_connection(dsn: str | None = None) -> psycopg.Connection:
    """Open a PostgreSQL connection using the provided DSN or config.ini credentials."""
    return psycopg.connect(dsn or load_db_dsn())


def build_posting_joins(
    pf_alias: str = "pf",
    rc_alias: str = "rc",
    loc_alias: str = "l",
    comp_alias: str = "c",
) -> str:
    """Standard dimension joins for postings_fact queries."""
    return (
        f"LEFT JOIN role_categories {rc_alias} ON {rc_alias}.role_category_id = {pf_alias}.role_category_id\n"
        f"LEFT JOIN locations {loc_alias} ON {loc_alias}.location_id = {pf_alias}.location_id\n"
        f"LEFT JOIN companies {comp_alias} ON {comp_alias}.company_id = {pf_alias}.company_id"
    )


def build_posting_filter_clause(
    filters: FilterCriteria | None,
    *,
    pf_alias: str = "pf",
    rc_alias: str = "rc",
    loc_alias: str = "l",
    comp_alias: str = "c",
) -> tuple[str, list[Any]]:
    """Translate FilterCriteria into a parameterized SQL WHERE clause and bound params."""
    if filters is None:
        return "WHERE 1=1", []

    clauses: list[str] = ["1=1"]
    params: list[Any] = []

    if filters.active_only:
        clauses.append(f"{pf_alias}.is_active = TRUE")

    if filters.salary_min is not None or filters.salary_max is not None:
        s_min = float(filters.salary_min) if filters.salary_min is not None else 0.0
        s_max = float(filters.salary_max) if filters.salary_max is not None else 1_000_000.0
        overlap_sql = (
            f"(COALESCE({pf_alias}.salary_max, {pf_alias}.salary_min) >= %s "
            f"AND COALESCE({pf_alias}.salary_min, {pf_alias}.salary_max) <= %s)"
        )
        if filters.include_undisclosed_salary:
            clauses.append(
                f"(({pf_alias}.salary_min IS NULL AND {pf_alias}.salary_max IS NULL) OR {overlap_sql})"
            )
        else:
            clauses.append(
                f"(({pf_alias}.salary_min IS NOT NULL OR {pf_alias}.salary_max IS NOT NULL) AND {overlap_sql})"
            )
        params.extend([s_min, s_max])
    elif not filters.include_undisclosed_salary:
        clauses.append(f"({pf_alias}.salary_min IS NOT NULL OR {pf_alias}.salary_max IS NOT NULL)")

    if filters.role_categories:
        clauses.append(f"{rc_alias}.role_category_name = ANY(%s)")
        params.append(list(filters.role_categories))

    if filters.states:
        clauses.append(f"{loc_alias}.state = ANY(%s)")
        params.append(list(filters.states))

    if filters.cities:
        clauses.append(f"{loc_alias}.city = ANY(%s)")
        params.append(list(filters.cities))

    if filters.experience_levels:
        clauses.append(f"{pf_alias}.seniority_level = ANY(%s)")
        params.append(list(filters.experience_levels))

    if filters.employment_types:
        clauses.append(f"{pf_alias}.employment_type = ANY(%s)")
        params.append(list(filters.employment_types))

    if filters.companies:
        clauses.append(f"{comp_alias}.company_name = ANY(%s)")
        params.append(list(filters.companies))

    if filters.required_skills:
        clauses.append(
            f"""EXISTS (
                SELECT 1
                FROM posting_skills ps_flt
                JOIN skills s_flt ON s_flt.skill_id = ps_flt.skill_id
                WHERE ps_flt.posting_id = {pf_alias}.posting_id
                  AND s_flt.skill_name = ANY(%s)
            )"""
        )
        params.append(list(filters.required_skills))

    return "WHERE " + " AND ".join(clauses), params


def fetch_filter_metadata(dsn: str | None = None) -> dict[str, Any]:
    """Fetch available dimension values and bounds to populate sidebar filter controls."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT role_category_name
                FROM role_categories
                ORDER BY role_category_name ASC;
                """
            )
            role_categories = [row[0] for row in cur.fetchall() if row[0]]

            cur.execute(
                """
                SELECT DISTINCT state, city
                FROM locations
                WHERE state IS NOT NULL AND state <> 'Unknown'
                ORDER BY state ASC, city ASC;
                """
            )
            loc_rows = cur.fetchall()
            states = sorted({r[0] for r in loc_rows if r[0]})
            cities_by_state: dict[str, list[str]] = {}
            for st_name, city_name in loc_rows:
                if city_name and city_name != "Unknown":
                    cities_by_state.setdefault(st_name, []).append(city_name)

            cur.execute(
                """
                SELECT DISTINCT seniority_level
                FROM postings_fact
                WHERE seniority_level IS NOT NULL AND seniority_level <> ''
                ORDER BY seniority_level ASC;
                """
            )
            raw_levels = [row[0] for row in cur.fetchall()]
            preferred_order = ["Intern", "Junior", "Executive", "Mid", "Senior", "Lead", "Manager"]
            experience_levels = [lvl for lvl in preferred_order if lvl in raw_levels] + [
                lvl for lvl in raw_levels if lvl not in preferred_order
            ]

            cur.execute(
                """
                SELECT DISTINCT employment_type
                FROM postings_fact
                WHERE employment_type IS NOT NULL AND employment_type <> ''
                ORDER BY employment_type ASC;
                """
            )
            employment_types = [row[0] for row in cur.fetchall()]

            cur.execute(
                """
                SELECT c.company_name, COUNT(pf.posting_id) AS cnt
                FROM companies c
                JOIN postings_fact pf ON pf.company_id = c.company_id
                WHERE c.company_name <> 'Unknown'
                GROUP BY c.company_name
                ORDER BY cnt DESC, c.company_name ASC;
                """
            )
            companies = [row[0] for row in cur.fetchall()]

            cur.execute(
                """
                SELECT skill_id, skill_name, COALESCE(skill_category, 'Other') AS skill_category, taxonomy_code
                FROM skills
                ORDER BY skill_category ASC, skill_name ASC;
                """
            )
            skills = [
                {
                    "skill_id": int(r[0]),
                    "skill_name": r[1],
                    "skill_category": r[2],
                    "taxonomy_code": r[3] or "",
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT
                    COALESCE(MIN(LEAST(salary_min, salary_max)), 1500),
                    COALESCE(MAX(GREATEST(salary_min, salary_max)), 30000),
                    COUNT(*)
                FROM postings_fact;
                """
            )
            sal_row = cur.fetchone()
            min_sal = float(sal_row[0]) if sal_row and sal_row[0] is not None else 1500.0
            max_sal = float(sal_row[1]) if sal_row and sal_row[1] is not None else 30000.0
            total_postings = int(sal_row[2]) if sal_row else 0

    return {
        "role_categories": role_categories,
        "states": states,
        "cities_by_state": cities_by_state,
        "experience_levels": experience_levels,
        "employment_types": employment_types,
        "companies": companies,
        "skills": skills,
        "salary_bounds": (int(min_sal // 500 * 500), int(((max_sal + 499) // 500) * 500)),
        "total_postings": total_postings,
    }


def count_filtered_postings(filters: FilterCriteria | None, dsn: str | None = None) -> int:
    """Return total postings matching the active FilterCriteria."""
    joins_sql = build_posting_joins()
    where_sql, params = build_posting_filter_clause(filters)
    query = f"""
        SELECT COUNT(pf.posting_id)
        FROM postings_fact pf
        {joins_sql}
        {where_sql};
    """
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            row = cur.fetchone()
            return int(row[0]) if row else 0

"""Raw posting cleaning, skill extraction, metadata normalization, and PostgreSQL loading modules."""

from processing.active_status import determine_is_active
from processing.analytics_loader import AnalyticsLoader
from processing.clean_text import BOILERPLATE_PATTERNS, build_clean_document_text, strip_html
from processing.company import extract_company_name, normalize_company_name
from processing.employment_type import normalize_employment_type
from processing.job_title import (
    ICT_TITLE_PATTERNS,
    NON_ICT_TITLE_PATTERNS,
    is_ict_related_job_title,
    normalize_job_title,
)
from processing.location import (
    CITY_ALIASES,
    CITY_TO_STATE,
    FEDERAL_TERRITORIES,
    IGNORED_LOCATION_PARTS,
    STATE_ALIASES,
    normalize_location,
)
from processing.posted_date import parse_posted_date
from processing.role_category import ROLE_CATEGORY_RULES, map_role_category
from processing.salary import extract_salary_range
from processing.schema import ensure_companies_schema
from processing.seniority import normalize_seniority_level
from processing.skill_extractor import ExtractedSkill, SkillExtractor
from processing.whitespace import normalize_whitespace

__all__ = [
    "AnalyticsLoader",
    "BOILERPLATE_PATTERNS",
    "CITY_ALIASES",
    "CITY_TO_STATE",
    "ExtractedSkill",
    "FEDERAL_TERRITORIES",
    "ICT_TITLE_PATTERNS",
    "IGNORED_LOCATION_PARTS",
    "NON_ICT_TITLE_PATTERNS",
    "ROLE_CATEGORY_RULES",
    "STATE_ALIASES",
    "SkillExtractor",
    "build_clean_document_text",
    "determine_is_active",
    "ensure_companies_schema",
    "extract_company_name",
    "extract_salary_range",
    "is_ict_related_job_title",
    "map_role_category",
    "normalize_company_name",
    "normalize_employment_type",
    "normalize_job_title",
    "normalize_location",
    "normalize_seniority_level",
    "normalize_whitespace",
    "parse_posted_date",
    "strip_html",
]

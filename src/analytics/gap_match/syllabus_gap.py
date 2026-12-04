from __future__ import annotations

from dataclasses import dataclass, field
import pandas as pd

from analytics.curriculum_syllabus import (
    get_covered_skill_names,
    has_available_syllabus,
    list_programmes,
)
from analytics.db import DB_DSN, FilterCriteria
from analytics.queries.skill_trends import fetch_skill_ranking, fetch_surging_decaying_skills


@dataclass
class SyllabusGapReport:
    """Structured result of evaluating market skill demand against an academic syllabus."""

    syllabus_available: bool
    programme_name: str | None
    prompt_message: str | None = None
    available_programmes: list[str] = field(default_factory=list)
    covered_syllabus_skills: list[str] = field(default_factory=list)
    aligned_market_skills: list[str] = field(default_factory=list)
    missing_market_skills: list[str] = field(default_factory=list)
    low_demand_syllabus_skills: list[str] = field(default_factory=list)
    market_skill_coverage_pct: float = 0.0
    demand_weighted_coverage_pct: float = 0.0
    indicator_table: pd.DataFrame = field(default_factory=pd.DataFrame)


def classify_gap_priority(covered: bool, share_pct: float, trend_direction: str) -> str:
    """Assign curriculum gap indicator status based on syllabus coverage, market share, and momentum."""
    if covered:
        return "Covered in Syllabus"
    if share_pct >= 15.0 or (share_pct >= 8.0 and trend_direction == "Surging"):
        return "Critical Gap"
    if share_pct >= 7.0 or trend_direction == "Surging":
        return "High Gap"
    return "Moderate Gap"


def evaluate_syllabus_gap(
    programme_name: str | None,
    filters: FilterCriteria | None = None,
    *,
    top_market_limit: int = 50,
    dsn: str | None = DB_DSN,
) -> SyllabusGapReport:
    """Evaluate set differences between market skill demand and programme syllabus skills.

    Prevents logical errors on empty syllabus lists by checking syllabus availability
    before computing coverage ratios or set differences.
    """
    programmes = list_programmes(dsn=dsn)
    non_empty_programmes = [
        p["programme_name"] for p in programmes if int(p.get("covered_count", 0)) > 0
    ]

    if not non_empty_programmes:
        return SyllabusGapReport(
            syllabus_available=False,
            programme_name=programme_name,
            prompt_message=(
                "No academic syllabus skill list has been uploaded or saved yet. "
                "Please upload a syllabus file or map programme skills below before running "
                "syllabus-skill comparison."
            ),
            available_programmes=[],
        )

    selected_prog = (programme_name or "").strip()
    if not selected_prog or not has_available_syllabus(selected_prog, dsn=dsn):
        return SyllabusGapReport(
            syllabus_available=False,
            programme_name=selected_prog or None,
            prompt_message=(
                "The selected programme has an empty syllabus skill list. "
                "Please select an existing programme with mapped skills or upload/configure one."
            ),
            available_programmes=non_empty_programmes,
        )

    syllabus_set = get_covered_skill_names(selected_prog, dsn=dsn)
    if not syllabus_set:
        return SyllabusGapReport(
            syllabus_available=False,
            programme_name=selected_prog,
            prompt_message=(
                "No covered skills found for this programme. Please update or upload a non-empty syllabus."
            ),
            available_programmes=non_empty_programmes,
        )

    market_df = fetch_skill_ranking(filters, limit=top_market_limit, dsn=dsn)
    momentum_df = fetch_surging_decaying_skills(filters, min_total_mentions=1, dsn=dsn)
    trend_map: dict[str, str] = {}
    if not momentum_df.empty:
        trend_map = dict(zip(momentum_df["skill_name"], momentum_df["trend_direction"]))

    if market_df.empty:
        return SyllabusGapReport(
            syllabus_available=True,
            programme_name=selected_prog,
            available_programmes=non_empty_programmes,
            covered_syllabus_skills=sorted(syllabus_set),
            low_demand_syllabus_skills=sorted(syllabus_set),
            indicator_table=pd.DataFrame(
                columns=[
                    "rank",
                    "skill_name",
                    "skill_category",
                    "mention_count",
                    "share_pct",
                    "trend_direction",
                    "covered",
                    "gap_indicator",
                ]
            ),
        )

    market_skills_ordered = market_df["skill_name"].tolist()
    market_set = set(market_skills_ordered)

    aligned = sorted(market_set & syllabus_set, key=lambda s: market_skills_ordered.index(s))
    missing = sorted(market_set - syllabus_set, key=lambda s: market_skills_ordered.index(s))
    low_demand = sorted(syllabus_set - market_set)

    market_cov_pct = round((len(aligned) * 100.0) / len(market_set), 1) if market_set else 0.0

    total_mentions = int(market_df["mention_count"].sum())
    covered_mask = market_df["skill_name"].isin(syllabus_set)
    covered_mentions = int(market_df.loc[covered_mask, "mention_count"].sum())
    weighted_cov_pct = (
        round((covered_mentions * 100.0) / total_mentions, 1) if total_mentions > 0 else 0.0
    )

    indicator_df = market_df.copy()
    indicator_df.insert(0, "rank", range(1, len(indicator_df) + 1))
    indicator_df["trend_direction"] = indicator_df["skill_name"].map(
        lambda s: trend_map.get(s, "Stable")
    )
    indicator_df["covered"] = indicator_df["skill_name"].isin(syllabus_set)
    indicator_df["gap_indicator"] = [
        classify_gap_priority(bool(cov), float(sh), str(tr))
        for cov, sh, tr in zip(
            indicator_df["covered"],
            indicator_df["share_pct"],
            indicator_df["trend_direction"],
        )
    ]

    return SyllabusGapReport(
        syllabus_available=True,
        programme_name=selected_prog,
        available_programmes=non_empty_programmes,
        covered_syllabus_skills=sorted(syllabus_set),
        aligned_market_skills=aligned,
        missing_market_skills=missing,
        low_demand_syllabus_skills=low_demand,
        market_skill_coverage_pct=market_cov_pct,
        demand_weighted_coverage_pct=weighted_cov_pct,
        indicator_table=indicator_df[
            [
                "rank",
                "skill_name",
                "skill_category",
                "mention_count",
                "share_pct",
                "trend_direction",
                "covered",
                "gap_indicator",
            ]
        ],
    )

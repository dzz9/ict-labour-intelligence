from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from analytics.db import DB_DSN, get_connection
from common.skill_taxonomy import SKILL_TAXONOMY, SkillSpec


def _taxonomy_by_lower_name() -> dict[str, SkillSpec]:
    return {spec.skill_name.lower(): spec for spec in SKILL_TAXONOMY}


def ensure_taxonomy_skills_seeded(dsn: str | None = DB_DSN) -> None:
    """Ensure all canonical SKILL_TAXONOMY entries exist in skills table for syllabus mapping."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT LOWER(skill_name) FROM skills;")
            existing = {r[0] for r in cur.fetchall() if r[0]}
            missing_rows = [
                (spec.skill_name, spec.skill_category, spec.taxonomy_code)
                for spec in SKILL_TAXONOMY
                if spec.skill_name.lower() not in existing
            ]
            if missing_rows:
                cur.executemany(
                    """
                    INSERT INTO skills (skill_name, skill_category, taxonomy_code)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (skill_name) DO NOTHING;
                    """,
                    missing_rows,
                )
        conn.commit()


def list_programmes(dsn: str | None = DB_DSN) -> list[dict[str, Any]]:
    """Return all academic programmes stored in curriculum_skills with coverage counts."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    programme_name,
                    COUNT(*) FILTER (WHERE covered IS TRUE) AS covered_count,
                    COUNT(*) AS total_rows,
                    MAX(last_reviewed) AS last_reviewed
                FROM curriculum_skills
                GROUP BY programme_name
                ORDER BY programme_name ASC;
                """
            )
            return [
                {
                    "programme_name": row[0],
                    "covered_count": int(row[1] or 0),
                    "total_rows": int(row[2] or 0),
                    "last_reviewed": row[3],
                }
                for row in cur.fetchall()
            ]


def has_available_syllabus(
    programme_name: str | None = None,
    dsn: str | None = DB_DSN,
) -> bool:
    """Check whether a non-empty syllabus-skill list (at least 1 covered skill) exists."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if programme_name and programme_name.strip():
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM curriculum_skills
                        WHERE programme_name = %s
                          AND covered IS TRUE
                    );
                    """,
                    (programme_name.strip(),),
                )
            else:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM curriculum_skills
                        WHERE covered IS TRUE
                    );
                    """
                )
            row = cur.fetchone()
            return bool(row[0]) if row else False


def get_programme_skill_mapping(
    programme_name: str,
    dsn: str | None = DB_DSN,
) -> list[dict[str, Any]]:
    """Return full skill catalogue joined with coverage flags for a specific programme."""
    prog = programme_name.strip()
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    s.skill_id,
                    s.skill_name,
                    COALESCE(s.skill_category, 'Other') AS skill_category,
                    COALESCE(s.taxonomy_code, '') AS taxonomy_code,
                    COALESCE(cs.covered, FALSE) AS covered,
                    cs.last_reviewed
                FROM skills s
                LEFT JOIN curriculum_skills cs
                    ON cs.skill_id = s.skill_id
                   AND cs.programme_name = %s
                ORDER BY COALESCE(s.skill_category, 'Other') ASC, s.skill_name ASC;
                """,
                (prog,),
            )
            return [
                {
                    "skill_id": int(r[0]),
                    "skill_name": r[1],
                    "skill_category": r[2],
                    "taxonomy_code": r[3],
                    "covered": bool(r[4]),
                    "last_reviewed": r[5],
                }
                for r in cur.fetchall()
            ]


def get_covered_skill_names(programme_name: str, dsn: str | None = DB_DSN) -> set[str]:
    """Return canonical skill_name set covered by the target academic programme."""
    prog = (programme_name or "").strip()
    if not prog:
        return set()
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.skill_name
                FROM curriculum_skills cs
                JOIN skills s ON s.skill_id = cs.skill_id
                WHERE cs.programme_name = %s
                  AND cs.covered IS TRUE;
                """,
                (prog,),
            )
            return {row[0] for row in cur.fetchall() if row[0]}


def save_programme_syllabus(
    programme_name: str,
    covered_skill_ids: set[int] | list[int],
    *,
    review_date: date | None = None,
    dsn: str | None = DB_DSN,
) -> dict[str, Any]:
    """Persist or update syllabus skill coverage mappings for an academic programme."""
    prog = (programme_name or "").strip()
    if not prog:
        raise ValueError("Programme name cannot be empty.")

    covered_set = {int(sid) for sid in covered_skill_ids}
    reviewed_on = review_date or date.today()

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT skill_id FROM skills ORDER BY skill_id ASC;")
            all_skill_ids = [int(r[0]) for r in cur.fetchall()]
            rows = [
                (sid, prog, sid in covered_set, reviewed_on)
                for sid in all_skill_ids
            ]
            if rows:
                cur.executemany(
                    """
                    INSERT INTO curriculum_skills (
                        skill_id,
                        programme_name,
                        covered,
                        last_reviewed
                    )
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (skill_id, programme_name) DO UPDATE
                    SET covered = EXCLUDED.covered,
                        last_reviewed = EXCLUDED.last_reviewed;
                    """,
                    rows,
                )
        conn.commit()

    return {
        "programme_name": prog,
        "covered_count": len(covered_set & set(all_skill_ids)),
        "total_skills": len(all_skill_ids),
        "last_reviewed": reviewed_on,
    }


def delete_programme_syllabus(programme_name: str, dsn: str | None = DB_DSN) -> int:
    """Delete all curriculum_skills rows for the given programme."""
    prog = (programme_name or "").strip()
    if not prog:
        return 0
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM curriculum_skills WHERE programme_name = %s;",
                (prog,),
            )
            deleted = cur.rowcount or 0
        conn.commit()
    return deleted


def _match_tokens_and_text_to_skills(
    tokens: list[str],
    free_text: str,
    db_skills: list[dict[str, Any]],
) -> tuple[set[int], list[str], list[str]]:
    """Match candidate skill strings and free-form syllabus text against DB skills & taxonomy."""
    by_lower_name = {s["skill_name"].lower(): s for s in db_skills}
    by_code = {s["taxonomy_code"].lower(): s for s in db_skills if s["taxonomy_code"]}

    matched_ids: set[int] = set()
    unmatched_tokens: list[str] = []

    compiled_specs: list[tuple[dict[str, Any], list[re.Pattern[str]]]] = []
    spec_map = _taxonomy_by_lower_name()
    for db_sk in db_skills:
        spec = spec_map.get(db_sk["skill_name"].lower())
        if spec:
            flags = 0 if spec.case_sensitive_regex else re.IGNORECASE
            patterns = [re.compile(pat, flags) for pat in spec.regex_patterns]
            compiled_specs.append((db_sk, patterns))

    for raw_tok in tokens:
        cleaned = str(raw_tok).strip()
        if not cleaned:
            continue
        low = cleaned.lower()
        if low in by_lower_name:
            matched_ids.add(by_lower_name[low]["skill_id"])
            continue
        if low in by_code:
            matched_ids.add(by_code[low]["skill_id"])
            continue

        tok_matched = False
        for db_sk, patterns in compiled_specs:
            if any(p.search(cleaned) for p in patterns):
                matched_ids.add(db_sk["skill_id"])
                tok_matched = True
        if not tok_matched:
            unmatched_tokens.append(cleaned)

    if free_text.strip():
        for db_sk, patterns in compiled_specs:
            if any(p.search(free_text) for p in patterns):
                matched_ids.add(db_sk["skill_id"])
        low_text = free_text.lower()
        for low_name, db_sk in by_lower_name.items():
            if len(low_name) >= 3 and re.search(rf"\b{re.escape(low_name)}\b", low_text):
                matched_ids.add(db_sk["skill_id"])

    id_to_name = {s["skill_id"]: s["skill_name"] for s in db_skills}
    matched_names = sorted(id_to_name[sid] for sid in matched_ids if sid in id_to_name)
    return matched_ids, matched_names, unmatched_tokens


def _is_truthy_covered(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"", "true", "t", "yes", "y", "1", "covered", "included"}:
        return True
    if text in {"false", "f", "no", "n", "0", "uncovered", "missing", "gap"}:
        return False
    return True


def parse_uploaded_syllabus_content(
    filename: str,
    raw_bytes: bytes,
    dsn: str | None = DB_DSN,
) -> dict[str, Any]:
    """Parse an uploaded CSV, XLSX, JSON, or TXT syllabus file into matched DB skill IDs."""
    ensure_taxonomy_skills_seeded(dsn)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT skill_id, skill_name, COALESCE(skill_category, 'Other'), COALESCE(taxonomy_code, '')
                FROM skills
                ORDER BY skill_name ASC;
                """
            )
            db_skills = [
                {
                    "skill_id": int(r[0]),
                    "skill_name": r[1],
                    "skill_category": r[2],
                    "taxonomy_code": r[3],
                }
                for r in cur.fetchall()
            ]

    suffix = Path(filename).suffix.lower()
    suggested_programme = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    tokens: list[str] = []
    free_text = ""

    if suffix in {".csv", ".tsv"}:
        decoded = raw_bytes.decode("utf-8-sig", errors="replace")
        sep = "\t" if suffix == ".tsv" else ","
        reader = list(csv.DictReader(io.StringIO(decoded), delimiter=sep))
        if reader and reader[0]:
            headers_map = {k.strip().lower(): k for k in reader[0].keys() if k is not None}
            skill_col = next(
                (
                    headers_map[c]
                    for c in ("skill_name", "skill", "skills", "name", "taxonomy_code", "competency")
                    if c in headers_map
                ),
                None,
            )
            cov_col = next(
                (headers_map[c] for c in ("covered", "included", "in_syllabus", "status") if c in headers_map),
                None,
            )
            prog_col = next(
                (headers_map[c] for c in ("programme_name", "programme", "program", "course") if c in headers_map),
                None,
            )
            if skill_col:
                for row in reader:
                    if prog_col and row.get(prog_col, "").strip():
                        suggested_programme = str(row[prog_col]).strip()
                    if cov_col is not None and not _is_truthy_covered(row.get(cov_col)):
                        continue
                    val = row.get(skill_col)
                    if val:
                        tokens.append(str(val).strip())
            else:
                free_text = decoded
        else:
            free_text = decoded

    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(io.BytesIO(raw_bytes))
        cols_lower = {str(c).strip().lower(): c for c in df.columns}
        skill_col = next(
            (cols_lower[c] for c in ("skill_name", "skill", "skills", "name", "taxonomy_code") if c in cols_lower),
            None,
        )
        cov_col = next(
            (cols_lower[c] for c in ("covered", "included", "in_syllabus", "status") if c in cols_lower),
            None,
        )
        prog_col = next(
            (cols_lower[c] for c in ("programme_name", "programme", "program") if c in cols_lower),
            None,
        )
        if skill_col is not None:
            for _, row in df.iterrows():
                if prog_col is not None and pd.notna(row[prog_col]) and str(row[prog_col]).strip():
                    suggested_programme = str(row[prog_col]).strip()
                if cov_col is not None and pd.notna(row[cov_col]) and not _is_truthy_covered(row[cov_col]):
                    continue
                if pd.notna(row[skill_col]):
                    tokens.append(str(row[skill_col]).strip())
        else:
            free_text = "\n".join(df.astype(str).agg(" ".join, axis=1).tolist())

    elif suffix == ".json":
        payload = json.loads(raw_bytes.decode("utf-8-sig", errors="replace"))
        if isinstance(payload, dict):
            if isinstance(payload.get("programme_name"), str) and payload["programme_name"].strip():
                suggested_programme = payload["programme_name"].strip()
            items = payload.get("skills") or payload.get("curriculum_skills") or []
        elif isinstance(payload, list):
            items = payload
        else:
            items = []

        for item in items:
            if isinstance(item, str):
                tokens.append(item)
            elif isinstance(item, dict):
                if "covered" in item and not _is_truthy_covered(item.get("covered")):
                    continue
                name_val = item.get("skill_name") or item.get("skill") or item.get("name") or item.get("taxonomy_code")
                if name_val:
                    tokens.append(str(name_val))
    else:
        decoded = raw_bytes.decode("utf-8-sig", errors="replace")
        lines = [ln.strip(" -*•\t\r") for ln in decoded.splitlines() if ln.strip()]
        if all(len(ln) <= 60 for ln in lines) and lines:
            tokens.extend(lines)
        free_text = decoded

    matched_ids, matched_names, unmatched = _match_tokens_and_text_to_skills(tokens, free_text, db_skills)
    return {
        "suggested_programme": suggested_programme or "Uploaded Programme Syllabus",
        "matched_skill_ids": sorted(matched_ids),
        "matched_skill_names": matched_names,
        "unmatched_items": unmatched,
    }

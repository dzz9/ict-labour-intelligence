from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg

from processing.company import normalize_company_name
from processing.skill_extractor import ExtractedSkill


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

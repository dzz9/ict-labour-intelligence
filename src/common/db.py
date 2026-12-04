from __future__ import annotations

import os
from pathlib import Path

import psycopg

from common.config import load_dotenv_if_present

ENV_DATABASE_URL = "DATABASE_URL"


def get_database_url(
    dsn: str | None = None,
    *,
    dotenv_path: str | Path | None = None,
) -> str:
    """Resolve the PostgreSQL connection URI from an explicit DSN or DATABASE_URL."""
    if dsn and dsn.strip():
        return dsn.strip()

    if dotenv_path is not None:
        load_dotenv_if_present(dotenv_path)

    env_dsn = os.getenv(ENV_DATABASE_URL, "").strip()
    if env_dsn:
        return env_dsn

    raise RuntimeError(
        "DATABASE_URL environment variable is not set. "
        "Export DATABASE_URL or define it in the root .env file "
        "(e.g., postgresql://user:pass@host:5432/dbname?sslmode=require)."
    )


def load_db_dsn(dotenv_path: str | Path | None = None) -> str:
    """Resolve PostgreSQL DSN from DATABASE_URL (and optional explicit .env path)."""
    return get_database_url(dotenv_path=dotenv_path)


def get_connection(dsn: str | None = None) -> psycopg.Connection:
    """Open a PostgreSQL connection using DATABASE_URL or an explicit DSN override."""
    return psycopg.connect(get_database_url(dsn))

"""Shared lightweight configuration, DATABASE_URL access, and skill taxonomy primitives."""

from common.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_DOTENV_PATH,
    PROJECT_ROOT,
    load_config,
    load_dotenv_if_present,
)
from common.db import ENV_DATABASE_URL, get_connection, get_database_url, load_db_dsn

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_DOTENV_PATH",
    "ENV_DATABASE_URL",
    "PROJECT_ROOT",
    "get_connection",
    "get_database_url",
    "load_config",
    "load_db_dsn",
    "load_dotenv_if_present",
]

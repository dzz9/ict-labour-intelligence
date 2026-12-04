from __future__ import annotations

import configparser
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "settings.ini"
DEFAULT_DOTENV_PATH = PROJECT_ROOT / ".env"


def _parse_env_value(raw_value: str) -> str:
    """Strip surrounding whitespace and matching quotes from a .env value."""
    value = raw_value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def load_dotenv_if_present(dotenv_path: str | Path | None = None) -> None:
    """Populate os.environ from a .env file without overriding existing environment variables."""
    path = Path(dotenv_path) if dotenv_path is not None else DEFAULT_DOTENV_PATH
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        os.environ.setdefault(key, _parse_env_value(raw_val))


# Auto-load the repository's local .env once on startup (real OS env vars take precedence).
load_dotenv_if_present(DEFAULT_DOTENV_PATH)


def load_config(config_path: str | Path | None = None) -> configparser.ConfigParser:
    """Load non-secret runtime settings from configs/settings.ini."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    parser = configparser.ConfigParser(interpolation=None)
    if path.exists():
        parser.read(path, encoding="utf-8")
    return parser

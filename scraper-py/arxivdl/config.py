import datetime
import json
import math
from pathlib import Path
from typing import NamedTuple, Optional

from arxivdl.categories import CATEGORIES

MIN_REQUEST_INTERVAL_SECONDS = 3
EARLIEST_DATE = datetime.date(2000, 1, 1)
LOCAL_HOST = "127.0.0.1"

REQUIRED_KEYS = (
    "pdf_root",
    "db_path",
    "min_submitted_date",
    "request_interval_seconds",
    "per_category_limit",
    "categories",
    "server_host",
    "server_port",
)


class ConfigError(ValueError):
    pass


class Config(NamedTuple):
    pdf_root: Path
    db_path: Path
    min_submitted_date: datetime.date
    request_interval_seconds: float
    per_category_limit: Optional[int]
    categories: tuple
    server_host: str
    server_port: int


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _path(data, key):
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{key}: cale nevida necesara")
    return Path(value)


def _date(value):
    if not isinstance(value, str):
        raise ConfigError("min_submitted_date: format YYYY-MM-DD necesar")
    try:
        date = datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError("min_submitted_date: format YYYY-MM-DD necesar") from exc
    if date < EARLIEST_DATE:
        raise ConfigError("min_submitted_date: minim 2000-01-01")
    return date


def _interval(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("request_interval_seconds: numar necesar")
    if not math.isfinite(value) or value < MIN_REQUEST_INTERVAL_SECONDS:
        raise ConfigError("request_interval_seconds: minim 3")
    return value


def _limit(value):
    if value is None:
        return None
    if not _is_int(value) or value < 1:
        raise ConfigError("per_category_limit: null sau intreg pozitiv")
    return value


def _categories(value):
    if not isinstance(value, list):
        raise ConfigError("categories: lista necesara")
    unknown = [code for code in value if code not in CATEGORIES]
    if unknown:
        raise ConfigError(f"categories: coduri necunoscute {unknown}")
    return tuple(value) if value else tuple(CATEGORIES)


def _host(value):
    if value != LOCAL_HOST:
        raise ConfigError("server_host: doar 127.0.0.1")
    return value


def _port(value):
    if not _is_int(value) or not 1024 <= value <= 65535:
        raise ConfigError("server_port: intreg intre 1024 si 65535")
    return value


def load_config(path):
    path = Path(path)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise ConfigError(f"nu pot citi {path}: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"JSON invalid in {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigError("radacina trebuie sa fie un obiect JSON")
    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise ConfigError(f"chei lipsa: {missing}")

    return Config(
        pdf_root=_path(data, "pdf_root"),
        db_path=_path(data, "db_path"),
        min_submitted_date=_date(data["min_submitted_date"]),
        request_interval_seconds=_interval(data["request_interval_seconds"]),
        per_category_limit=_limit(data["per_category_limit"]),
        categories=_categories(data["categories"]),
        server_host=_host(data["server_host"]),
        server_port=_port(data["server_port"]),
    )

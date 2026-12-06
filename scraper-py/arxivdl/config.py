import datetime
import json
import math
import os
from pathlib import Path
from typing import NamedTuple

from arxivdl.categories import CATEGORIES

MIN_REQUEST_INTERVAL_SECONDS = 3
MIN_PDF_INTERVAL_SECONDS = 15
MAX_TRANCHE_MINUTES = 480
MAX_CATEGORY_LIMIT = 1_000_000
EARLIEST_DATE = datetime.date(2000, 1, 1)
LOCAL_HOST = "127.0.0.1"

REQUIRED_KEYS = (
    "pdf_root",
    "db_path",
    "min_submitted_date",
    "request_interval_seconds",
    "pdf_interval_seconds",
    "per_category_limit",
    "categories",
    "night_start",
    "night_end",
    "tranche_minutes",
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
    pdf_interval_seconds: float
    per_category_limit: int
    categories: tuple
    night_start: datetime.time
    night_end: datetime.time
    tranche_minutes: int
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


def _interval(key, value, minimum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{key}: numar necesar")
    if not math.isfinite(value) or value < minimum:
        raise ConfigError(f"{key}: minim {minimum}")
    return value


def _limit(value):
    if not _is_int(value) or not 1 <= value <= MAX_CATEGORY_LIMIT:
        raise ConfigError(f"per_category_limit: intreg intre 1 si {MAX_CATEGORY_LIMIT}")
    return value


def _clock(key, value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ConfigError(f"{key}: format HH:MM necesar")
    try:
        return datetime.time.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError(f"{key}: format HH:MM necesar") from exc


def _tranche(value):
    if not _is_int(value) or not 1 <= value <= MAX_TRANCHE_MINUTES:
        raise ConfigError(f"tranche_minutes: intreg intre 1 si {MAX_TRANCHE_MINUTES}")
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


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise ConfigError(f"nu pot citi {path}: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"JSON invalid in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("radacina trebuie sa fie un obiect JSON")
    return data


def load_config(path):
    path = Path(path)
    data = _read(path)
    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise ConfigError(f"chei lipsa: {missing}")

    return Config(
        pdf_root=_path(data, "pdf_root"),
        db_path=_path(data, "db_path"),
        min_submitted_date=_date(data["min_submitted_date"]),
        request_interval_seconds=_interval(
            "request_interval_seconds",
            data["request_interval_seconds"],
            MIN_REQUEST_INTERVAL_SECONDS,
        ),
        pdf_interval_seconds=_interval(
            "pdf_interval_seconds",
            data["pdf_interval_seconds"],
            MIN_PDF_INTERVAL_SECONDS,
        ),
        per_category_limit=_limit(data["per_category_limit"]),
        categories=_categories(data["categories"]),
        night_start=_clock("night_start", data["night_start"]),
        night_end=_clock("night_end", data["night_end"]),
        tranche_minutes=_tranche(data["tranche_minutes"]),
        server_host=_host(data["server_host"]),
        server_port=_port(data["server_port"]),
    )


def save_limit(path, value):
    path = Path(path)
    data = _read(path)
    data["per_category_limit"] = _limit(value)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)

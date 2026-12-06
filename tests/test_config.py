import datetime
import json
from pathlib import Path

import pytest

from arxivdl.categories import CATEGORIES
from arxivdl.config import ConfigError, load_config, save_limit


def valid_data(tmp_path):
    return {
        "pdf_root": str(tmp_path / "CS"),
        "db_path": str(tmp_path / "data" / "queue.sqlite"),
        "min_submitted_date": "2000-01-01",
        "request_interval_seconds": 3,
        "pdf_interval_seconds": 15,
        "per_category_limit": 500,
        "categories": [],
        "night_start": "22:00",
        "night_end": "06:00",
        "tranche_minutes": 60,
        "server_host": "127.0.0.1",
        "server_port": 8765,
    }


def write(tmp_path, data):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_categories_has_40_cs_entries():
    assert len(CATEGORIES) == 40
    assert all(code.startswith("cs.") for code in CATEGORIES)
    assert CATEGORIES["cs.CE"] == "Computational Engineering, Finance, and Science"
    assert CATEGORIES["cs.GL"] == "General Literature"


def test_valid_config_loads(tmp_path):
    config = load_config(write(tmp_path, valid_data(tmp_path)))
    assert config.request_interval_seconds == 3
    assert config.server_host == "127.0.0.1"
    assert config.per_category_limit == 500
    assert config.pdf_interval_seconds == 15
    assert config.night_start == datetime.time(22, 0)
    assert config.night_end == datetime.time(6, 0)
    assert config.tranche_minutes == 60
    assert config.pdf_root == tmp_path / "CS"


def test_empty_categories_means_all(tmp_path):
    config = load_config(write(tmp_path, valid_data(tmp_path)))
    assert config.categories == tuple(CATEGORIES)


def test_selected_categories_kept(tmp_path):
    data = valid_data(tmp_path)
    data["categories"] = ["cs.GL", "cs.AI"]
    config = load_config(write(tmp_path, data))
    assert config.categories == ("cs.GL", "cs.AI")


def test_example_config_is_valid():
    example = Path(__file__).resolve().parent.parent / "config.example.json"
    config = load_config(example)
    assert config.min_submitted_date.year == 2000


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "absent.json")


def test_invalid_json_raises(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


@pytest.mark.parametrize(
    "key, value",
    [
        ("request_interval_seconds", 2),
        ("request_interval_seconds", "3"),
        ("request_interval_seconds", float("nan")),
        ("server_host", "0.0.0.0"),
        ("server_port", 0),
        ("min_submitted_date", "1999-12-31"),
        ("min_submitted_date", "2000/01/01"),
        ("categories", ["cs.XX"]),
        ("categories", "cs.AI"),
        ("per_category_limit", 0),
        ("per_category_limit", None),
        ("per_category_limit", 1_000_001),
        ("pdf_interval_seconds", 14),
        ("pdf_interval_seconds", float("inf")),
        ("night_start", "25:00"),
        ("night_end", "6"),
        ("tranche_minutes", 0),
        ("tranche_minutes", 481),
        ("per_category_limit", True),
        ("pdf_root", ""),
    ],
)
def test_invalid_values_raise(tmp_path, key, value):
    data = valid_data(tmp_path)
    data[key] = value
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, data))


def test_missing_key_raises(tmp_path):
    data = valid_data(tmp_path)
    del data["db_path"]
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, data))


def test_save_limit_updates_only_limit(tmp_path):
    path = write(tmp_path, valid_data(tmp_path))
    save_limit(path, 20)
    config = load_config(path)
    assert config.per_category_limit == 20
    assert config.server_port == 8765


def test_save_limit_rejects_invalid(tmp_path):
    path = write(tmp_path, valid_data(tmp_path))
    with pytest.raises(ConfigError):
        save_limit(path, 0)
    assert load_config(path).per_category_limit == 500

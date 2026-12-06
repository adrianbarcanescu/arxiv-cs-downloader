import csv

import pytest

from arxivdl.organizer import (
    MAX_PATH_CHARS,
    OrganizerError,
    category_folder,
    cleanup_parts,
    pdf_path,
    write_index,
)
from arxivdl.queue_db import QueueDB
from test_queue_db import STATE, make_entry


def test_category_folder_uses_exact_name(tmp_path):
    folder = category_folder(tmp_path, "cs.CE")
    assert folder == tmp_path / "Computational Engineering, Finance, and Science"
    assert folder.is_dir()


def test_pdf_path_sanitizes_title(tmp_path):
    path = pdf_path(tmp_path, "2301.00001", 2, 'A: Title / with <bad>? "chars"* |x|.')
    assert path.name == "2301.00001v2 - A Title with bad chars x.pdf"


def test_pdf_path_old_style_id(tmp_path):
    assert pdf_path(tmp_path, "cs/0001016", 1, "T").name == "cs_0001016v1 - T.pdf"


def test_pdf_path_shortens_long_title(tmp_path):
    path = pdf_path(tmp_path, "2301.00001", 1, "word " * 200)
    assert len(str(path)) + len(".part") <= MAX_PATH_CHARS
    assert path.name.startswith("2301.00001v1 - word")
    assert path.suffix == ".pdf"
    assert not path.stem.endswith((" ", "."))


def test_pdf_path_counts_utf16_units(tmp_path):
    path = pdf_path(tmp_path, "2301.00001", 1, "𝓐" * 300)
    assert len(str(path).encode("utf-16-le")) // 2 + len(".part") <= MAX_PATH_CHARS


def test_write_index_survives_locked_target(tmp_path, monkeypatch):
    import os as os_module

    db = QueueDB(tmp_path / "q.sqlite")
    db.record_page("cs.GL", [make_entry("a")], STATE, True, 10)

    def locked(source, target):
        raise PermissionError("index.csv deschis in Excel")

    monkeypatch.setattr(os_module, "replace", locked)
    assert write_index(db, tmp_path / "CS", "cs.GL") is None
    db.close()
    assert not list((tmp_path / "CS" / "General Literature").glob("*.tmp"))


def test_pdf_path_folder_too_long_raises(tmp_path):
    with pytest.raises(OrganizerError):
        pdf_path(tmp_path / ("x" * 250), "2301.00001", 1, "T")


def test_pdf_path_empty_title(tmp_path):
    assert pdf_path(tmp_path, "2301.00001", 1, "???").name == "2301.00001v1.pdf"


def test_write_index_lists_primary_and_cross_lists(tmp_path):
    db = QueueDB(tmp_path / "q.sqlite")
    db.record_page(
        "cs.GL",
        [make_entry("a", day=2), make_entry("x", primary="cs.AI", categories=("cs.AI", "cs.GL"))],
        STATE,
        True,
        10,
    )
    root = tmp_path / "CS"
    target = pdf_path(category_folder(root, "cs.GL"), "a", 1, "Title a")
    db.mark_done("a", target, "ab" * 32, 123)

    index = write_index(db, root, "cs.GL")
    db.close()

    assert index == root / "General Literature" / "index.csv"
    with open(index, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["arxiv_id"] for r in rows] == ["a", "x"]
    assert rows[0]["file"] == "General Literature\\a" + "v1 - Title a.pdf"
    assert rows[0]["status"] == "done"
    assert rows[1]["primary_category"] == "cs.AI"
    assert rows[1]["file"] == ""
    assert not list(index.parent.glob("*.tmp"))


def test_cleanup_parts_removes_only_parts(tmp_path):
    folder = category_folder(tmp_path, "cs.GL")
    (folder / "a.pdf.part").write_bytes(b"x")
    (folder / "b.pdf").write_bytes(b"x")
    (tmp_path / "loose.part").write_bytes(b"x")
    assert cleanup_parts(tmp_path) == 2
    assert [p.name for p in folder.iterdir()] == ["b.pdf"]

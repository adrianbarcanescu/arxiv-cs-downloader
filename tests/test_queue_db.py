import datetime

import pytest

from arxivdl.arxiv_api import Entry
from arxivdl.queue_db import QueueDB


def make_entry(arxiv_id, primary="cs.GL", categories=None, day=1, version=1):
    return Entry(
        arxiv_id=arxiv_id,
        version=version,
        title=f"Title {arxiv_id}",
        published=datetime.date(2020, 1, day),
        updated=datetime.date(2020, 1, day),
        primary_category=primary,
        categories=tuple(categories or (primary,)),
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}v{version}",
    )


STATE = {"windows": [["2000-01-01", "2020-12-31"]], "offset": 0}


@pytest.fixture
def db(tmp_path):
    queue = QueueDB(tmp_path / "data" / "queue.sqlite")
    yield queue
    queue.close()


def statuses(db):
    rows = db.connection.execute("SELECT arxiv_id, status FROM articles").fetchall()
    return {row["arxiv_id"]: row["status"] for row in rows}


def test_schema_uses_wal(db):
    mode = db.connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "wal"


def test_primary_entries_become_pending_up_to_cap(db):
    entries = [make_entry("a", day=3), make_entry("b", day=2), make_entry("c", day=1)]
    db.record_page("cs.GL", entries, STATE, finished=False, cap=2)
    assert statuses(db) == {"a": "pending", "b": "pending", "c": "skipped"}


def test_cross_lists_are_skipped_and_promoted_later(db):
    db.record_page(
        "cs.GL",
        [make_entry("x", primary="cs.AI", categories=("cs.AI", "cs.GL")),
         make_entry("m", primary="math.CO", categories=("math.CO", "cs.GL"))],
        STATE,
        finished=True,
        cap=10,
    )
    assert statuses(db) == {"x": "skipped", "m": "skipped"}
    db.record_page(
        "cs.AI",
        [make_entry("x", primary="cs.AI", categories=("cs.AI", "cs.GL"))],
        STATE,
        finished=True,
        cap=10,
    )
    assert statuses(db)["x"] == "pending"
    assert statuses(db)["m"] == "skipped"


def test_memberships_cover_all_cs_categories(db):
    db.record_page(
        "cs.GL",
        [make_entry("x", primary="cs.AI", categories=("cs.AI", "cs.GL", "math.CO"))],
        STATE,
        finished=True,
        cap=10,
    )
    assert [r["arxiv_id"] for r in db.index_rows("cs.GL")] == ["x"]
    assert [r["arxiv_id"] for r in db.index_rows("cs.AI")] == ["x"]
    assert db.categories_of("x") == ["cs.AI", "cs.GL"]


def test_recording_twice_creates_no_duplicates(db):
    page = [make_entry("a")]
    db.record_page("cs.GL", page, STATE, finished=False, cap=10)
    db.record_page("cs.GL", page, STATE, finished=False, cap=10)
    assert db.connection.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1


def test_newer_version_updates_pending_but_not_done(db):
    db.record_page("cs.GL", [make_entry("a"), make_entry("b")], STATE, False, 10)
    db.mark_done("b", "B.pdf", "ff", 10)
    db.record_page(
        "cs.GL", [make_entry("a", version=2), make_entry("b", version=3)], STATE, False, 10
    )
    rows = {r["arxiv_id"]: r for r in db.connection.execute("SELECT * FROM articles")}
    assert rows["a"]["version"] == 2
    assert rows["b"]["version"] == 1
    assert rows["b"]["status"] == "done"


def test_harvest_state_persists_and_needs_harvest(db, tmp_path):
    assert db.needs_harvest("cs.GL", cap=2)
    db.record_page("cs.GL", [make_entry("a")], {"windows": [], "offset": 7}, False, 2)
    assert db.harvest_state("cs.GL") == {"windows": [], "offset": 7}
    assert db.needs_harvest("cs.GL", cap=2)
    db.record_page("cs.GL", [make_entry("b")], STATE, False, 2)
    assert not db.needs_harvest("cs.GL", cap=2)
    assert db.needs_harvest("cs.GL", cap=3)
    db.record_page("cs.GL", [], STATE, True, 3)
    assert not db.needs_harvest("cs.GL", cap=100)

    db.close()
    reopened = QueueDB(tmp_path / "data" / "queue.sqlite")
    assert reopened.harvest_state("cs.GL") == STATE
    assert not reopened.needs_harvest("cs.GL", cap=100)
    reopened.close()


def test_next_pending_balances_categories_newest_first(db):
    db.record_page("cs.GL", [make_entry("g1", day=1), make_entry("g2", day=5)], STATE, False, 10)
    db.record_page(
        "cs.AI",
        [make_entry("a1", primary="cs.AI", day=9), make_entry("a2", primary="cs.AI", day=2)],
        STATE,
        False,
        10,
    )
    db.mark_done("a1", "x.pdf", "ff", 1)
    assert db.next_pending(["cs.GL", "cs.AI"])["arxiv_id"] == "g2"
    assert db.next_pending(["cs.AI"])["arxiv_id"] == "a2"
    assert db.next_pending(["cs.CV"]) is None


def test_mark_failed_and_retry(db):
    db.record_page("cs.GL", [make_entry("a")], STATE, False, 10)
    assert db.bump_attempts("a") == 1
    db.mark_failed("a", "HTTP 404")
    row = db.connection.execute("SELECT * FROM articles").fetchone()
    assert row["status"] == "failed" and row["error"] == "HTTP 404"
    assert db.retry_failed(cap=10) == 1
    row = db.connection.execute("SELECT * FROM articles").fetchone()
    assert row["status"] == "pending" and row["attempts"] == 0


def test_apply_cap_promotes_newest_skipped(db):
    entries = [make_entry("a", day=3), make_entry("b", day=2), make_entry("c", day=1)]
    db.record_page("cs.GL", entries, STATE, False, 1)
    assert db.apply_cap("cs.GL", 2) == 1
    assert statuses(db) == {"a": "pending", "b": "pending", "c": "skipped"}


def test_category_stats(db):
    db.record_page("cs.GL", [make_entry("a"), make_entry("b")], STATE, True, 10)
    db.mark_done("a", "a.pdf", "ff", 1000)
    stats = db.category_stats(["cs.GL", "cs.AI"])
    assert stats["cs.GL"] == {"done": 1, "pending": 1, "failed": 0, "harvested": True}
    assert stats["cs.AI"] == {"done": 0, "pending": 0, "failed": 0, "harvested": False}


def test_estimate_uses_cap_until_harvested(db):
    db.record_page("cs.GL", [make_entry("a"), make_entry("b")], STATE, True, 10)
    db.mark_done("a", "a.pdf", "ff", 3_000_000)
    estimate = db.estimate(["cs.GL", "cs.AI"], cap=5, pdf_interval=15)
    assert estimate["pdfs"] == 1 + 5
    assert estimate["seconds"] == 6 * 15
    assert estimate["bytes"] == 6 * 3_000_000


def test_settings_roundtrip(db):
    assert db.get_setting("tranche", {"used": 0}) == {"used": 0}
    db.set_setting("tranche", {"used": 120, "active": True})
    assert db.get_setting("tranche") == {"used": 120, "active": True}


def test_record_page_is_atomic(db):
    bad = make_entry("b")._replace(primary_category=None)
    with pytest.raises(Exception):
        db.record_page("cs.GL", [make_entry("a"), bad], STATE, False, 10)
    assert statuses(db) == {}
    assert db.harvest_state("cs.GL") is None


def test_retry_failed_respects_cap(db):
    db.record_page("cs.GL", [make_entry("a", day=3), make_entry("b", day=2)], STATE, True, 10)
    db.mark_failed("a", "x")
    db.mark_failed("b", "x")
    db.record_page("cs.GL", [make_entry("c", day=1)], STATE, True, 10)
    assert db.retry_failed(cap=2) == 1
    assert statuses(db) == {"a": "pending", "b": "skipped", "c": "pending"}

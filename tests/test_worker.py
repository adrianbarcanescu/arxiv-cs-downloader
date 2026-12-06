import datetime
import urllib.parse

import pytest

from arxivdl.arxiv_api import ArxivApiError, ArxivForbidden
from arxivdl.config import Config
from arxivdl.queue_db import QueueDB
from arxivdl.worker import MAX_HARVEST_ERRORS, Worker
from test_arxiv_api import entry, feed, make_client
from test_queue_db import STATE, make_entry


def make_config(tmp_path, **changes):
    values = dict(
        pdf_root=tmp_path / "CS",
        db_path=tmp_path / "q.sqlite",
        min_submitted_date=datetime.date(2000, 1, 1),
        request_interval_seconds=3,
        pdf_interval_seconds=15,
        per_category_limit=20,
        categories=("cs.GL",),
        night_start=datetime.time(22, 0),
        night_end=datetime.time(6, 0),
        tranche_minutes=60,
        server_host="127.0.0.1",
        server_port=8765,
    )
    values.update(changes)
    return Config(**values)


class FakeDownloader:
    def __init__(self, queue, outcomes=None):
        self.queue = queue
        self.outcomes = list(outcomes or [])
        self.rows = []

    def download(self, row):
        self.rows.append(row["arxiv_id"])
        if self.outcomes:
            raise self.outcomes.pop(0)
        self.queue.mark_done(row["arxiv_id"], "x.pdf", "ff", 1)
        return "done"


@pytest.fixture
def db(tmp_path):
    queue = QueueDB(tmp_path / "q.sqlite")
    yield queue
    queue.close()


def make_worker(tmp_path, db, responses, outcomes=None, **changes):
    client, opener = make_client(responses)
    downloader = FakeDownloader(db, outcomes)
    worker = Worker(
        make_config(tmp_path, **changes),
        db,
        client,
        downloader,
        today=lambda: datetime.date(2001, 12, 31),
    )
    return worker, opener, downloader


def test_harvest_then_download_then_idle(tmp_path, db):
    worker, opener, downloader = make_worker(
        tmp_path, db, [feed(1, 0, [entry("0101001", 1)])]
    )
    assert worker.step() == ("harvest", "cs.GL")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(opener.urls[0]).query)
    assert query["max_results"] == ["100"]
    assert query["sortOrder"] == ["descending"]
    assert worker.step() == ("download", "0101001")
    assert worker.step() == ("idle", "")
    assert downloader.rows == ["0101001"]


def test_forbidden_on_harvest_blocks_everything(tmp_path, db):
    worker, opener, _ = make_worker(tmp_path, db, [ArxivForbidden("HTTP 403")])
    action, reason = worker.step()
    assert action == "blocked" and "403" in reason
    assert db.get_setting("blocked")["reason"] == reason
    assert worker.step()[0] == "blocked"
    assert len(opener.urls) == 1


def test_forbidden_on_download_blocks(tmp_path, db):
    db.record_page("cs.GL", [make_entry("a")], STATE, True, 20)
    worker, _, downloader = make_worker(tmp_path, db, [], [ArxivForbidden("HTTP 403")])
    assert worker.step()[0] == "blocked"
    assert worker.step()[0] == "blocked"
    assert downloader.rows == ["a"]


def test_transient_harvest_error_propagates_then_marks_failed(tmp_path, db):
    errors = [ArxivApiError("pagina goala")] * MAX_HARVEST_ERRORS
    worker, _, _ = make_worker(tmp_path, db, errors)
    for _ in range(MAX_HARVEST_ERRORS - 1):
        with pytest.raises(ArxivApiError):
            worker.step()
    assert worker.step() == ("harvest_failed", "cs.GL")
    assert "pagina goala" in db.get_setting("harvest_failed")["cs.GL"]
    assert worker.step() == ("idle", "")
    worker.prepare()
    assert db.get_setting("harvest_failed") == {}
    worker.client.opener.responses.append(feed(0, 0, []))
    assert worker.step() == ("harvest", "cs.GL")


def test_prepare_cleans_parts_and_applies_cap(tmp_path, db):
    db.record_page(
        "cs.GL", [make_entry("a", day=2), make_entry("b", day=1)], STATE, True, 1
    )
    folder = tmp_path / "CS" / "General Literature"
    folder.mkdir(parents=True)
    (folder / "x.pdf.part").write_bytes(b"x")
    worker, _, _ = make_worker(tmp_path, db, [], per_category_limit=2)
    assert worker.prepare() == {"removed_parts": 1, "promoted": 1}
    assert (folder / "index.csv").exists()
    assert db.category_stats(["cs.GL"])["cs.GL"]["pending"] == 2


def test_clear_block(tmp_path, db):
    worker, _, _ = make_worker(tmp_path, db, [ArxivForbidden("HTTP 403")])
    worker.step()
    worker.clear_block()
    assert db.get_setting("blocked") is None


def test_failed_download_frees_slot_for_skipped(tmp_path, db):
    db.record_page("cs.GL", [make_entry("a", day=2), make_entry("b", day=1)], STATE, True, 1)
    worker, _, _ = make_worker(tmp_path, db, [], per_category_limit=1)

    def fail(row):
        db.mark_failed(row["arxiv_id"], "HTTP 404")
        return "failed"

    worker.downloader.download = fail
    assert worker.step() == ("download", "a")
    assert db.next_pending(["cs.GL"])["arxiv_id"] == "b"


def test_retry_failed_uses_cap(tmp_path, db):
    db.record_page("cs.GL", [make_entry("a")], STATE, True, 20)
    db.mark_failed("a", "x")
    worker, _, _ = make_worker(tmp_path, db, [])
    assert worker.retry_failed() == 1

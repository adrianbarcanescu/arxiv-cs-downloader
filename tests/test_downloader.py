import csv

import pytest

from arxivdl.arxiv_api import ArxivForbidden
from arxivdl.downloader import (
    DownloadError,
    Downloader,
    TransientDownloadError,
    pdf_url,
)
from arxivdl.queue_db import QueueDB
from test_pdfcheck import VALID
from test_queue_db import STATE, make_entry


class CountingLimiter:
    def __init__(self):
        self.calls = 0
        self.done_calls = 0

    def wait(self):
        self.calls += 1

    def done(self):
        self.done_calls += 1


class FakeFetch:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.urls = []

    def __call__(self, url, destination):
        self.urls.append(url)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            destination.write_bytes(b"partial")
            raise outcome
        destination.write_bytes(outcome)


@pytest.fixture
def setup(tmp_path, checker):
    db = QueueDB(tmp_path / "q.sqlite")
    db.record_page(
        "cs.GL",
        [make_entry("2301.00001", categories=("cs.GL", "cs.AI"))],
        STATE,
        True,
        10,
    )
    pdf_limiter, global_limiter = CountingLimiter(), CountingLimiter()

    def make(outcomes, max_attempts=3):
        fetch = FakeFetch(outcomes)
        downloader = Downloader(
            db,
            tmp_path / "CS",
            checker,
            pdf_limiter,
            global_limiter,
            fetch=fetch,
            max_attempts=max_attempts,
        )
        return downloader, fetch

    yield db, make, tmp_path / "CS", (pdf_limiter, global_limiter)
    db.close()


def row(db):
    return db.connection.execute("SELECT * FROM articles").fetchone()


def test_pdf_url_uses_export_host():
    assert pdf_url("cs/0001016", 2) == "https://export.arxiv.org/pdf/cs/0001016v2"


def test_download_success(setup):
    db, make, root, limiters = setup
    downloader, fetch = make([VALID])
    assert downloader.download(row(db)) == "done"
    record = row(db)
    target = root / "General Literature" / "2301.00001v1 - Title 2301.00001.pdf"
    assert record["status"] == "done"
    assert record["file_path"] == str(target)
    assert record["size"] == len(VALID)
    assert target.read_bytes() == VALID
    assert not list(root.rglob("*.part"))
    assert fetch.urls == ["https://export.arxiv.org/pdf/2301.00001v1"]
    assert [limiter.calls for limiter in limiters] == [1, 1]
    assert [limiter.done_calls for limiter in limiters] == [1, 1]
    for name in ("General Literature", "Artificial Intelligence"):
        with open(root / name / "index.csv", encoding="utf-8-sig") as handle:
            assert list(csv.DictReader(handle))[0]["status"] == "done"


def test_invalid_pdf_is_failed(setup):
    db, make, root, _ = setup
    downloader, _ = make([b"<html>not a pdf</html>"])
    assert downloader.download(row(db)) == "failed"
    assert row(db)["status"] == "failed"
    assert row(db)["error"] == "antet %PDF lipsa"
    assert not list(root.rglob("*.pdf*"))


def test_permanent_http_error_is_failed(setup):
    db, make, root, _ = setup
    downloader, _ = make([DownloadError("HTTP 404")])
    assert downloader.download(row(db)) == "failed"
    assert row(db)["error"] == "HTTP 404"
    assert not list(root.rglob("*.part"))


def test_transient_errors_retry_then_fail(setup):
    db, make, root, _ = setup
    downloader, _ = make([TransientDownloadError("HTTP 503")] * 2, max_attempts=2)
    with pytest.raises(TransientDownloadError):
        downloader.download(row(db))
    assert row(db)["status"] == "pending"
    assert row(db)["attempts"] == 1
    assert downloader.download(row(db)) == "failed"
    assert row(db)["status"] == "failed"
    assert not list(root.rglob("*.part"))


def test_forbidden_propagates_and_keeps_pending(setup):
    db, make, root, _ = setup
    downloader, _ = make([ArxivForbidden("HTTP 403")])
    with pytest.raises(ArxivForbidden):
        downloader.download(row(db))
    assert row(db)["status"] == "pending"
    assert not list(root.rglob("*.part"))


def test_existing_valid_file_is_recovered_without_request(setup):
    db, make, root, limiters = setup
    folder = root / "General Literature"
    folder.mkdir(parents=True)
    (folder / "2301.00001v1 - Title 2301.00001.pdf").write_bytes(VALID)
    downloader, fetch = make([])
    assert downloader.download(row(db)) == "done"
    assert fetch.urls == []
    assert [limiter.calls for limiter in limiters] == [0, 0]


def test_rename_failure_counts_attempts(setup, monkeypatch):
    from arxivdl.pdfcheck import PdfCheckError

    db, make, root, _ = setup
    downloader, _ = make([VALID, VALID], max_attempts=2)

    def locked(source, target):
        raise PdfCheckError("redenumire esuata (Win32 32)")

    monkeypatch.setattr(downloader.checker, "rename", locked)
    with pytest.raises(TransientDownloadError):
        downloader.download(row(db))
    assert row(db)["attempts"] == 1
    assert downloader.download(row(db)) == "failed"
    assert not list(root.rglob("*.part"))


def test_path_error_fails_without_request(setup, monkeypatch):
    from arxivdl import downloader as downloader_module
    from arxivdl.organizer import OrganizerError

    db, make, _, _ = setup

    def too_long(*args):
        raise OrganizerError("cale prea lunga")

    monkeypatch.setattr(downloader_module, "pdf_path", too_long)
    downloader, fetch = make([])
    assert downloader.download(row(db)) == "failed"
    assert row(db)["error"] == "cale prea lunga"
    assert fetch.urls == []

import http.client
import os
import urllib.error
import urllib.request

from arxivdl.arxiv_api import TIMEOUT_SECONDS, USER_AGENT, ArxivForbidden
from arxivdl.organizer import (
    PART_SUFFIX,
    OrganizerError,
    category_folder,
    pdf_path,
    write_index,
)
from arxivdl.pdfcheck import PdfCheckError

PDF_BASE = "https://export.arxiv.org/pdf/"
CHUNK_BYTES = 1 << 16
TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504}


class DownloadError(RuntimeError):
    pass


class TransientDownloadError(RuntimeError):
    pass


def pdf_url(arxiv_id, version):
    return f"{PDF_BASE}{arxiv_id}v{version}"


def urllib_fetch(url, destination):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            expected = response.headers.get("Content-Length")
            received = 0
            with open(destination, "wb") as handle:
                while True:
                    chunk = response.read(CHUNK_BYTES)
                    if not chunk:
                        break
                    handle.write(chunk)
                    received += len(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if expected is not None and expected.isdigit() and int(expected) != received:
                raise TransientDownloadError(
                    f"descarcare incompleta: {received} din {expected} octeti"
                )
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise ArxivForbidden(f"HTTP 403 pentru {url}") from exc
        if exc.code in TRANSIENT_STATUS:
            raise TransientDownloadError(f"HTTP {exc.code}") from exc
        raise DownloadError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        raise TransientDownloadError(f"retea: {exc}") from exc


class Downloader:
    def __init__(
        self,
        queue,
        pdf_root,
        checker,
        pdf_limiter,
        global_limiter,
        fetch=urllib_fetch,
        max_attempts=3,
    ):
        self.queue = queue
        self.pdf_root = pdf_root
        self.checker = checker
        self.pdf_limiter = pdf_limiter
        self.global_limiter = global_limiter
        self.fetch = fetch
        self.max_attempts = max_attempts

    def _refresh_indexes(self, arxiv_id):
        for category in self.queue.categories_of(arxiv_id):
            write_index(self.queue, self.pdf_root, category)

    def _finish(self, arxiv_id, target, result):
        self.queue.mark_done(arxiv_id, target, result.sha256, result.size)
        self._refresh_indexes(arxiv_id)
        return "done"

    def _fail(self, arxiv_id, reason):
        self.queue.mark_failed(arxiv_id, reason)
        self._refresh_indexes(arxiv_id)
        return "failed"

    def _retry_or_fail(self, arxiv_id, part, reason):
        if part is not None:
            part.unlink(missing_ok=True)
        if self.queue.bump_attempts(arxiv_id) >= self.max_attempts:
            return self._fail(arxiv_id, reason)
        raise TransientDownloadError(reason)

    def download(self, row):
        arxiv_id = row["arxiv_id"]
        try:
            folder = category_folder(self.pdf_root, row["primary_category"])
            target = pdf_path(folder, arxiv_id, row["version"], row["title"])
        except OrganizerError as exc:
            return self._fail(arxiv_id, str(exc))
        except OSError as exc:
            return self._retry_or_fail(arxiv_id, None, f"folder: {exc}")
        part = target.with_name(target.name + PART_SUFFIX)
        try:
            return self._download(row, target, part)
        except (PdfCheckError, OSError) as exc:
            return self._retry_or_fail(arxiv_id, part, str(exc))

    def _download(self, row, target, part):
        arxiv_id = row["arxiv_id"]
        if target.exists():
            existing = self.checker.verify(target)
            if existing.ok:
                return self._finish(arxiv_id, target, existing)

        self.pdf_limiter.wait()
        self.global_limiter.wait()
        try:
            try:
                self.fetch(pdf_url(arxiv_id, row["version"]), part)
            finally:
                self.pdf_limiter.done()
                self.global_limiter.done()
        except ArxivForbidden:
            part.unlink(missing_ok=True)
            raise
        except DownloadError as exc:
            part.unlink(missing_ok=True)
            return self._fail(arxiv_id, str(exc))
        except TransientDownloadError as exc:
            return self._retry_or_fail(arxiv_id, part, str(exc))

        result = self.checker.verify(part)
        if not result.ok:
            part.unlink(missing_ok=True)
            return self._fail(arxiv_id, result.reason)
        self.checker.rename(part, target)
        return self._finish(arxiv_id, target, result)

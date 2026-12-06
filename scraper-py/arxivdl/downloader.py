import http.client
import os
import urllib.error
import urllib.request

from arxivdl.arxiv_api import TIMEOUT_SECONDS, USER_AGENT, ArxivForbidden
from arxivdl.organizer import PART_SUFFIX, category_folder, pdf_path, write_index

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
            with open(destination, "wb") as handle:
                while True:
                    chunk = response.read(CHUNK_BYTES)
                    if not chunk:
                        break
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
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

    def download(self, row):
        arxiv_id = row["arxiv_id"]
        folder = category_folder(self.pdf_root, row["primary_category"])
        target = pdf_path(folder, arxiv_id, row["version"], row["title"])
        if target.exists():
            existing = self.checker.verify(target)
            if existing.ok:
                return self._finish(arxiv_id, target, existing)

        part = target.with_name(target.name + PART_SUFFIX)
        self.pdf_limiter.wait()
        self.global_limiter.wait()
        try:
            self.fetch(pdf_url(arxiv_id, row["version"]), part)
        except ArxivForbidden:
            part.unlink(missing_ok=True)
            raise
        except DownloadError as exc:
            part.unlink(missing_ok=True)
            return self._fail(arxiv_id, str(exc))
        except TransientDownloadError as exc:
            part.unlink(missing_ok=True)
            if self.queue.bump_attempts(arxiv_id) >= self.max_attempts:
                return self._fail(arxiv_id, str(exc))
            raise

        result = self.checker.verify(part)
        if not result.ok:
            part.unlink(missing_ok=True)
            return self._fail(arxiv_id, result.reason)
        self.checker.rename(part, target)
        return self._finish(arxiv_id, target, result)

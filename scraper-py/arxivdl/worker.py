import datetime

from arxivdl.arxiv_api import MAX_PAGE_SIZE, ArxivApiError, ArxivForbidden
from arxivdl.harvester import harvest_step, new_state
from arxivdl.organizer import cleanup_parts, write_index

MAX_HARVEST_ERRORS = 5
MIN_PAGE_SIZE = 100


def _utc_today():
    return datetime.datetime.now(datetime.timezone.utc).date()


class Worker:
    def __init__(self, config, queue, client, downloader, today=_utc_today):
        self.config = config
        self.queue = queue
        self.client = client
        self.downloader = downloader
        self.today = today

    @property
    def cap(self):
        return self.config.per_category_limit

    @property
    def page_size(self):
        return min(MAX_PAGE_SIZE, max(MIN_PAGE_SIZE, 2 * self.cap))

    def prepare(self):
        self.queue.set_setting("harvest_failed", {})
        self.queue.set_setting("harvest_errors", {})
        removed = cleanup_parts(self.config.pdf_root)
        promoted = 0
        for category in self.config.categories:
            promoted += self.queue.apply_cap(category, self.cap)
            write_index(self.queue, self.config.pdf_root, category)
        return {"removed_parts": removed, "promoted": promoted}

    def blocked(self):
        return self.queue.get_setting("blocked")

    def clear_block(self):
        self.queue.set_setting("blocked", None)

    def retry_failed(self):
        return self.queue.retry_failed(self.cap)

    def _block(self, exc):
        reason = str(exc)
        self.queue.set_setting(
            "blocked",
            {
                "reason": reason,
                "at": datetime.datetime.now(datetime.timezone.utc).isoformat(
                    timespec="seconds"
                ),
            },
        )
        return ("blocked", reason)

    def _harvest(self, category):
        state = self.queue.harvest_state(category) or new_state(self.today())
        try:
            items, state, finished = harvest_step(
                self.client, category, state, page_size=self.page_size
            )
        except ArxivForbidden:
            raise
        except ArxivApiError as exc:
            errors = self.queue.get_setting("harvest_errors", {})
            errors[category] = errors.get(category, 0) + 1
            self.queue.set_setting("harvest_errors", errors)
            if errors[category] < MAX_HARVEST_ERRORS:
                raise
            failed = self.queue.get_setting("harvest_failed", {})
            failed[category] = str(exc)
            self.queue.set_setting("harvest_failed", failed)
            return ("harvest_failed", category)
        self.queue.record_page(category, items, state, finished, self.cap)
        errors = self.queue.get_setting("harvest_errors", {})
        if errors.pop(category, None) is not None:
            self.queue.set_setting("harvest_errors", errors)
        return ("harvest", category)

    def step(self):
        blocked = self.blocked()
        if blocked:
            return ("blocked", blocked["reason"])
        try:
            failed = self.queue.get_setting("harvest_failed", {})
            for category in self.config.categories:
                if category not in failed and self.queue.needs_harvest(category, self.cap):
                    return self._harvest(category)
            row = self.queue.next_pending(self.config.categories)
            if row is None:
                return ("idle", "")
            self.downloader.download(row)
            self.queue.apply_cap(row["primary_category"], self.cap)
            return ("download", row["arxiv_id"])
        except ArxivForbidden as exc:
            return self._block(exc)

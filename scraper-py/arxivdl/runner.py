import datetime
import logging
import math
import threading
import time

from arxivdl.arxiv_api import ArxivApiError
from arxivdl.downloader import TransientDownloadError

POLL_SECONDS = 30
IDLE_SECONDS = 60
BASE_BACKOFF_SECONDS = 60
MAX_BACKOFF_SECONDS = 1800

log = logging.getLogger("arxivdl")


class Runner:
    def __init__(
        self,
        worker,
        scheduler,
        now=datetime.datetime.now,
        monotonic=time.monotonic,
        exit_at_night_end=False,
    ):
        self.worker = worker
        self.scheduler = scheduler
        self.now = now
        self.monotonic = monotonic
        self.exit_at_night_end = exit_at_night_end
        self.started_in_night = None
        self.decision = None
        self.last_action = ""
        self.last_detail = ""
        self.last_error = ""
        self.failures = 0
        self.stop_event = threading.Event()
        self._last_tick = None
        self._accounting = False

    def _backoff(self, error):
        self.last_error = str(error)
        delay = min(BASE_BACKOFF_SECONDS * 2**self.failures, MAX_BACKOFF_SECONDS)
        self.failures += 1
        log.warning("eroare tranzitorie, reiau in %s s: %s", delay, error)
        return delay

    def _cap(self, delay):
        if delay <= 0 or self.decision is None:
            return delay
        return max(1, min(delay, math.ceil(self.decision.remaining_seconds)))

    def run_once(self):
        tick = self.monotonic()
        if self._accounting and self._last_tick is not None:
            self.scheduler.account(tick - self._last_tick)
        self._last_tick = tick

        decision = self.scheduler.decide(self.now())
        self.decision = decision
        if self.started_in_night is None:
            self.started_in_night = decision.mode == "night"
        self._accounting = decision.mode == "day" and decision.allowed

        if not decision.allowed:
            if self.exit_at_night_end and self.started_in_night and decision.mode == "day":
                return ("exit", 0)
            return ("paused", POLL_SECONDS)

        try:
            action, detail = self.worker.step()
        except (ArxivApiError, TransientDownloadError) as exc:
            return ("backoff", self._cap(self._backoff(exc)))

        self.failures = 0
        self.last_action, self.last_detail = action, detail
        if action == "download":
            self.last_error = ""
        delay = {"idle": IDLE_SECONDS, "blocked": POLL_SECONDS}.get(action, 0)
        return (action, self._cap(delay))

    def run(self):
        self.worker.prepare()
        while not self.stop_event.is_set():
            try:
                action, delay = self.run_once()
            except Exception as exc:
                log.exception("eroare neasteptata")
                action, delay = "backoff", self._backoff(exc)
            if action == "exit":
                log.info("fereastra de noapte s-a incheiat; oprire")
                break
            if delay:
                self.stop_event.wait(delay)

    def stop(self):
        self.stop_event.set()

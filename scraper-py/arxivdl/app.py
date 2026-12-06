import datetime
import logging
import sys
import threading
import time
from pathlib import Path

from arxivdl.arxiv_api import ArxivClient, RateLimiter, urllib_opener
from arxivdl.config import load_config
from arxivdl.downloader import Downloader, urllib_fetch
from arxivdl.lock import InstanceLock
from arxivdl.pdfcheck import DEFAULT_DLL, PdfCheck
from arxivdl.queue_db import QueueDB
from arxivdl.runner import Runner
from arxivdl.scheduler import Scheduler, windows_notify
from arxivdl.worker import Worker

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config.json"
LAST_REQUEST_KEY = "last_request_at"
LAST_PDF_KEY = "last_pdf_at"

log = logging.getLogger("arxivdl")


def ensure_dll(dll_path):
    dll_path = Path(dll_path)
    if dll_path.is_file():
        return dll_path
    sys.path.insert(0, str(PROJECT_ROOT / "core-c"))
    import build

    return build.build()["dll"]


class App:
    def __init__(
        self,
        config_path=DEFAULT_CONFIG,
        exit_at_night_end=False,
        now=datetime.datetime.now,
        opener=urllib_opener,
        fetch=urllib_fetch,
        clock=time.time,
        sleep=time.sleep,
        dll_path=DEFAULT_DLL,
        notify=windows_notify,
    ):
        self.config_path = Path(config_path)
        self.config = load_config(self.config_path)
        self.exit_at_night_end = exit_at_night_end
        self.now = now
        self.opener = opener
        self.fetch = fetch
        self.clock = clock
        self.sleep = sleep
        self.dll_path = dll_path
        self.notify = notify
        self.lock = InstanceLock(Path(self.config.db_path).parent / "arxivdl.lock")
        self.runner = None
        self.error = None
        self.thread = None
        self.finished = threading.Event()

    def open_queue(self):
        return QueueDB(self.config.db_path)

    def scheduler(self, queue):
        return Scheduler(
            queue,
            self.config.night_start,
            self.config.night_end,
            self.config.tranche_minutes,
            notify=self.notify,
        )

    def _limiter(self, queue, interval, key):
        def save(moment):
            queue.set_setting(key, moment)

        return RateLimiter(
            interval,
            clock=self.clock,
            sleep=self.sleep,
            last=queue.get_setting(key),
            on_done=save,
        )

    def make_limiters(self, queue):
        global_limiter = self._limiter(
            queue, self.config.request_interval_seconds, LAST_REQUEST_KEY
        )
        pdf_limiter = self._limiter(queue, self.config.pdf_interval_seconds, LAST_PDF_KEY)
        return global_limiter, pdf_limiter

    def build_runner(self, queue):
        global_limiter, pdf_limiter = self.make_limiters(queue)
        client = ArxivClient(limiter=global_limiter, opener=self.opener)
        downloader = Downloader(
            queue,
            self.config.pdf_root,
            PdfCheck(ensure_dll(self.dll_path)),
            pdf_limiter,
            global_limiter,
            fetch=self.fetch,
        )
        worker = Worker(self.config, queue, client, downloader)
        return Runner(
            worker,
            self.scheduler(queue),
            now=self.now,
            exit_at_night_end=self.exit_at_night_end,
        )

    def reload_config(self):
        self.config = load_config(self.config_path)
        if self.runner is not None:
            self.runner.worker.config = self.config
        return self.config

    def _run(self, ready):
        queue = self.open_queue()
        try:
            self.runner = self.build_runner(queue)
            ready.set()
            self.runner.worker.prepare()
            self.runner.run()
        except Exception as exc:
            self.error = str(exc)
            log.exception("worker oprit de o eroare")
        finally:
            ready.set()
            queue.close()
            self.finished.set()

    def start(self):
        self.lock.acquire()
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self.thread.start()
        ready.wait()

    def stop(self, timeout=30):
        if self.runner is not None:
            self.runner.stop()
        if self.thread is not None:
            self.thread.join(timeout)
            if self.thread.is_alive():
                log.warning("worker inca activ; blocarea ramane pana la iesirea procesului")
                return
        self.lock.release()

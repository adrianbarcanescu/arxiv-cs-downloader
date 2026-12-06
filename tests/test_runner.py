import datetime
import xml.etree.ElementTree as ET

import pytest

from arxivdl.arxiv_api import ArxivApiError
from arxivdl.downloader import TransientDownloadError
from arxivdl.queue_db import QueueDB
from arxivdl.runner import MAX_BACKOFF_SECONDS, Runner
from arxivdl.scheduler import Scheduler
from arxivdl.taskxml import build_task_xml, night_hours, write_task_xml

NIGHT = (datetime.time(22, 0), datetime.time(6, 0))
TASK_NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


class FakeWorker:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.prepared = False

    def prepare(self):
        self.prepared = True
        return {}

    def step(self):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class Clock:
    def __init__(self, now):
        self.now = now
        self.ticks = 0.0

    def wall(self):
        return self.now

    def monotonic(self):
        return self.ticks


@pytest.fixture
def parts(tmp_path):
    db = QueueDB(tmp_path / "q.sqlite")
    scheduler = Scheduler(db, *NIGHT, tranche_minutes=60, notify=lambda t, m: None)
    yield db, scheduler
    db.close()


def make_runner(scheduler, outcomes, now, exit_at_night_end=False):
    clock = Clock(now)
    runner = Runner(
        FakeWorker(outcomes),
        scheduler,
        now=clock.wall,
        monotonic=clock.monotonic,
        exit_at_night_end=exit_at_night_end,
    )
    return runner, clock


def test_night_runs_steps(parts):
    _, scheduler = parts
    runner, _ = make_runner(scheduler, [("download", "a"), ("idle", "")],
                            datetime.datetime(2026, 12, 6, 23, 0))
    assert runner.run_once() == ("download", 0)
    assert runner.run_once() == ("idle", 60)


def test_day_without_tranche_pauses(parts):
    _, scheduler = parts
    runner, _ = make_runner(scheduler, [], datetime.datetime(2026, 12, 7, 10, 0))
    action, delay = runner.run_once()
    assert action == "paused" and delay > 0


def test_day_tranche_time_is_accounted(parts):
    db, scheduler = parts
    scheduler.approve()
    runner, clock = make_runner(scheduler, [("download", "a"), ("download", "b")],
                                datetime.datetime(2026, 12, 7, 10, 0))
    runner.run_once()
    clock.ticks += 40
    runner.run_once()
    assert db.get_setting("tranche")["used_seconds"] == pytest.approx(40)


def test_idle_sleep_capped_by_tranche_remaining(parts):
    _, scheduler = parts
    scheduler.approve()
    scheduler.account(3590)
    runner, _ = make_runner(scheduler, [("idle", "")], datetime.datetime(2026, 12, 7, 10, 0))
    assert runner.run_once() == ("idle", 10)


def test_transient_errors_back_off_exponentially(parts):
    _, scheduler = parts
    errors = [ArxivApiError("x"), TransientDownloadError("y")] + [ArxivApiError("z")] * 8
    runner, _ = make_runner(scheduler, errors + [("download", "a"), ArxivApiError("w")],
                            datetime.datetime(2026, 12, 6, 23, 0))
    delays = [runner.run_once()[1] for _ in range(10)]
    assert delays[:3] == [60, 120, 240]
    assert max(delays) == MAX_BACKOFF_SECONDS
    assert runner.last_error == "z"
    assert runner.run_once() == ("download", 0)
    assert runner.run_once() == ("backoff", 60)


def test_blocked_polls(parts):
    _, scheduler = parts
    runner, _ = make_runner(scheduler, [("blocked", "HTTP 403")],
                            datetime.datetime(2026, 12, 6, 23, 0))
    action, delay = runner.run_once()
    assert action == "blocked" and delay > 0


def test_exit_at_night_end(parts):
    _, scheduler = parts
    runner, clock = make_runner(scheduler, [("download", "a")],
                                datetime.datetime(2026, 12, 6, 23, 0), exit_at_night_end=True)
    runner.run_once()
    clock.now = datetime.datetime(2026, 12, 7, 6, 0)
    assert runner.run_once() == ("exit", 0)


def test_late_task_start_in_day_exits(parts):
    _, scheduler = parts
    runner, _ = make_runner(scheduler, [], datetime.datetime(2026, 12, 7, 10, 0),
                            exit_at_night_end=True)
    assert runner.run_once()[0] == "exit"


def test_night_hours():
    assert night_hours(*NIGHT) == 8
    assert night_hours(datetime.time(12, 0), datetime.time(14, 30)) == 2.5


def test_task_xml_has_wake_and_schedule(tmp_path):
    text = build_task_xml(
        r"C:\Python314\pythonw.exe",
        r"D:\Proiect\config.json",
        r"D:\Proiect\scraper-py",
        *NIGHT,
        start_date=datetime.date(2026, 12, 6),
    )
    root = ET.fromstring(text)
    assert root.find("t:Settings/t:WakeToRun", TASK_NS).text == "true"
    assert root.find("t:Settings/t:MultipleInstancesPolicy", TASK_NS).text == "IgnoreNew"
    assert root.find("t:Settings/t:ExecutionTimeLimit", TASK_NS).text == "PT9H"
    trigger = root.find("t:Triggers/t:CalendarTrigger", TASK_NS)
    assert trigger.find("t:StartBoundary", TASK_NS).text == "2026-12-06T22:00:00"
    assert trigger.find("t:ScheduleByDay/t:DaysInterval", TASK_NS).text == "1"
    action = root.find("t:Actions/t:Exec", TASK_NS)
    assert action.find("t:Command", TASK_NS).text == r"C:\Python314\pythonw.exe"
    arguments = action.find("t:Arguments", TASK_NS).text
    assert arguments == (
        r'-m arxivdl serve --exit-at-night-end --no-browser --config "D:\Proiect\config.json"'
    )
    assert action.find("t:WorkingDirectory", TASK_NS).text == r"D:\Proiect\scraper-py"

    path = tmp_path / "task.xml"
    write_task_xml(path, text)
    assert path.read_bytes()[:2] == b"\xff\xfe"
    assert path.read_text(encoding="utf-16") == text


def test_continuous_day_keeps_downloading(parts):
    _, scheduler = parts
    scheduler.start_continuous()
    runner, _ = make_runner(scheduler, [("download", "a"), ("download", "b")],
                            datetime.datetime(2026, 12, 7, 10, 0))
    assert runner.run_once()[0] == "download"
    assert runner.run_once()[0] == "download"


def test_task_instance_still_exits_at_night_end_in_continuous(parts):
    _, scheduler = parts
    scheduler.start_continuous()
    runner, _ = make_runner(scheduler, [], datetime.datetime(2026, 12, 7, 10, 0),
                            exit_at_night_end=True)
    assert runner.run_once()[0] == "exit"

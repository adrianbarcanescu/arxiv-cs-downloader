import datetime
import os
import subprocess
import sys

import pytest

from arxivdl.lock import AlreadyRunning, InstanceLock
from arxivdl.queue_db import QueueDB
from arxivdl.scheduler import Scheduler, in_night, notification_command

NIGHT = (datetime.time(22, 0), datetime.time(6, 0))


def at(hour, minute=0, day=7):
    return datetime.datetime(2026, 12, day, hour, minute)


@pytest.mark.parametrize(
    "hour, minute, expected",
    [(22, 0, True), (23, 59, True), (0, 0, True), (5, 59, True), (6, 0, False),
     (12, 0, False), (21, 59, False)],
)
def test_in_night_wraps_midnight(hour, minute, expected):
    assert in_night(datetime.time(hour, minute), *NIGHT) is expected


def test_in_night_same_day_window():
    assert in_night(datetime.time(13, 0), datetime.time(12, 0), datetime.time(14, 0))
    assert not in_night(datetime.time(15, 0), datetime.time(12, 0), datetime.time(14, 0))


class Notes:
    def __init__(self):
        self.messages = []

    def __call__(self, title, message):
        self.messages.append((title, message))
        return True


@pytest.fixture
def scheduler(tmp_path):
    db = QueueDB(tmp_path / "q.sqlite")
    notes = Notes()
    yield Scheduler(db, *NIGHT, tranche_minutes=60, notify=notes), notes, db
    db.close()


def test_night_is_allowed_until_night_end(scheduler):
    sched, _, _ = scheduler
    decision = sched.decide(at(23, 30))
    assert decision.mode == "night" and decision.allowed
    assert decision.remaining_seconds == 6.5 * 3600


def test_day_without_approval_is_paused(scheduler):
    sched, notes, _ = scheduler
    decision = sched.decide(at(10))
    assert decision.mode == "day" and not decision.allowed
    assert not decision.awaiting_approval
    assert notes.messages == []


def test_day_tranche_runs_then_requests_approval_once(scheduler):
    sched, notes, _ = scheduler
    sched.approve()
    assert sched.decide(at(10)).allowed
    sched.account(1800)
    decision = sched.decide(at(10, 30))
    assert decision.allowed and decision.remaining_seconds == 1800
    sched.account(1800)
    decision = sched.decide(at(11))
    assert not decision.allowed and decision.awaiting_approval
    sched.decide(at(11, 5))
    assert len(notes.messages) == 1
    sched.approve()
    assert sched.decide(at(11, 6)).allowed


def test_tranche_counter_survives_restart(scheduler, tmp_path):
    sched, notes, db = scheduler
    sched.approve()
    sched.account(3000)
    again = Scheduler(db, *NIGHT, tranche_minutes=60, notify=notes)
    assert again.decide(at(10)).remaining_seconds == 600


def test_night_ends_active_day_tranche(scheduler):
    sched, _, _ = scheduler
    sched.approve()
    sched.account(600)
    assert sched.decide(at(22, 30)).mode == "night"
    assert not sched.decide(at(7)).allowed


def test_pause_stops_tranche(scheduler):
    sched, _, _ = scheduler
    sched.approve()
    sched.pause()
    decision = sched.decide(at(10))
    assert not decision.allowed and not decision.awaiting_approval


def test_account_ignored_without_active_tranche(scheduler):
    sched, _, db = scheduler
    sched.account(100)
    assert db.get_setting("tranche", {}).get("used_seconds", 0) == 0


def test_notification_command_passes_text_via_environment():
    command, env = notification_command("Titlu", "Mesaj \"cu\" ghilimele; $x")
    assert command[0].lower().endswith("powershell.exe")
    assert "Mesaj" not in " ".join(command)
    assert env["ARXIVDL_TITLE"] == "Titlu"
    assert env["ARXIVDL_MESSAGE"] == "Mesaj \"cu\" ghilimele; $x"


def test_lock_blocks_second_instance(tmp_path):
    path = tmp_path / "app.lock"
    first = InstanceLock(path)
    first.acquire()
    second = InstanceLock(path)
    with pytest.raises(AlreadyRunning):
        second.acquire()
    first.release()
    second.acquire()
    second.release()


def test_lock_released_when_process_dies(tmp_path):
    path = tmp_path / "app.lock"
    code = (
        "import sys; sys.path.insert(0, sys.argv[2]);"
        "from arxivdl.lock import InstanceLock;"
        "InstanceLock(sys.argv[1]).acquire(); import os; os._exit(1)"
    )
    package = os.path.join(os.path.dirname(__file__), "..", "scraper-py")
    subprocess.run([sys.executable, "-c", code, str(path), package], check=False)
    lock = InstanceLock(path)
    lock.acquire()
    lock.release()


def test_failed_notification_is_retried(tmp_path):
    db = QueueDB(tmp_path / "q.sqlite")
    calls = []

    def flaky(title, message):
        calls.append(title)
        return len(calls) > 1

    sched = Scheduler(db, *NIGHT, tranche_minutes=1, notify=flaky)
    sched.approve()
    sched.account(60)
    sched.decide(at(10))
    sched.decide(at(10, 1))
    sched.decide(at(10, 2))
    assert len(calls) == 2
    db.close()


def test_approve_is_not_lost_to_concurrent_account(tmp_path):
    db = QueueDB(tmp_path / "q.sqlite")
    other = QueueDB(tmp_path / "q.sqlite")
    worker_side = Scheduler(db, *NIGHT, tranche_minutes=60, notify=Notes())
    ui_side = Scheduler(other, *NIGHT, tranche_minutes=60, notify=Notes())
    worker_side.approve()
    worker_side.account(3590)
    ui_side.approve()
    worker_side.account(5)
    assert worker_side.tranche()["used_seconds"] == 5
    db.close()
    other.close()


def test_continuous_runs_all_day_without_approval(scheduler):
    sched, notes, _ = scheduler
    sched.start_continuous()
    for hour in (7, 12, 21):
        decision = sched.decide(at(hour))
        assert decision.mode == "day" and decision.allowed and decision.continuous
        assert not decision.awaiting_approval
    sched.account(5 * 3600)
    assert sched.decide(at(21, 30)).allowed
    assert notes.messages == []


def test_continuous_sleeps_are_capped_at_night_start(scheduler):
    sched, _, _ = scheduler
    sched.start_continuous()
    assert sched.decide(at(21, 0)).remaining_seconds == 3600


def test_continuous_survives_night_and_restart(scheduler):
    sched, notes, db = scheduler
    sched.start_continuous()
    assert sched.decide(at(23)).mode == "night"
    again = Scheduler(db, *NIGHT, tranche_minutes=60, notify=notes)
    assert again.decide(at(9, day=8)).allowed
    assert again.is_continuous()


def test_continuous_clears_pending_approval(scheduler):
    sched, _, _ = scheduler
    sched.approve()
    sched.account(3600)
    assert sched.decide(at(11)).awaiting_approval
    sched.start_continuous()
    decision = sched.decide(at(11, 1))
    assert decision.allowed and not decision.awaiting_approval


def test_pause_stops_continuous(scheduler):
    sched, _, _ = scheduler
    sched.start_continuous()
    sched.pause()
    assert not sched.is_continuous()
    decision = sched.decide(at(10))
    assert not decision.allowed and not decision.continuous
    assert sched.decide(at(23)).allowed

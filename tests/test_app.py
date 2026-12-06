import datetime
import json
import xml.etree.ElementTree as ET

import pytest

from arxivdl.__main__ import main
from arxivdl.app import App
from arxivdl.lock import AlreadyRunning
from test_arxiv_api import entry, feed
from test_pdfcheck import VALID

NIGHT = datetime.datetime(2026, 12, 6, 23, 0)


class FakeClock:
    def __init__(self):
        self.now = 1_000_000.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def write_config(tmp_path, **changes):
    data = {
        "pdf_root": str(tmp_path / "CS"),
        "db_path": str(tmp_path / "data" / "queue.sqlite"),
        "min_submitted_date": "2000-01-01",
        "request_interval_seconds": 3,
        "pdf_interval_seconds": 15,
        "per_category_limit": 2,
        "categories": ["cs.GL"],
        "night_start": "22:00",
        "night_end": "06:00",
        "tranche_minutes": 60,
        "server_host": "127.0.0.1",
        "server_port": 8765,
    }
    data.update(changes)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_app(tmp_path, built, responses, pdfs):
    clock = FakeClock()
    urls = []

    def opener(url):
        urls.append(url)
        return responses.pop(0)

    def fetch(url, destination):
        urls.append(url)
        destination.write_bytes(pdfs.pop(0))

    app = App(
        write_config(tmp_path),
        now=lambda: NIGHT,
        opener=opener,
        fetch=fetch,
        clock=clock.time,
        sleep=clock.sleep,
        dll_path=built["dll"],
        notify=lambda title, message: None,
    )
    return app, clock, urls


def test_end_to_end_night_run(tmp_path, built):
    page = feed(2, 0, [entry("0101002", 1, published="2001-01-02T00:00:00Z"),
                       entry("0101001", 1, published="2001-01-01T00:00:00Z")])
    app, clock, urls = make_app(tmp_path, built, [page], [VALID, VALID])
    queue = app.open_queue()
    runner = app.build_runner(queue)
    runner.worker.prepare()
    actions = [runner.run_once()[0] for _ in range(4)]
    assert actions == ["harvest", "download", "download", "idle"]
    assert urls[1] == "https://export.arxiv.org/pdf/0101002v1"
    assert len(list((tmp_path / "CS" / "General Literature").glob("*.pdf"))) == 2
    assert clock.sleeps == [pytest.approx(3), pytest.approx(15)]
    assert queue.get_setting("last_pdf_at") == clock.now
    queue.close()


def test_limiters_seeded_after_restart(tmp_path, built):
    app, clock, _ = make_app(tmp_path, built, [], [])
    queue = app.open_queue()
    queue.set_setting("last_request_at", clock.now - 1)
    queue.set_setting("last_pdf_at", clock.now - 5)
    global_limiter, pdf_limiter = app.make_limiters(queue)
    pdf_limiter.wait()
    global_limiter.wait()
    assert clock.sleeps == [pytest.approx(10)]
    queue.close()


def test_single_instance(tmp_path, built):
    first, _, _ = make_app(tmp_path, built, [], [])
    second, _, _ = make_app(tmp_path, built, [], [])
    first.lock.acquire()
    with pytest.raises(AlreadyRunning):
        second.lock.acquire()
    first.lock.release()


def test_cli_task_xml(tmp_path):
    config = write_config(tmp_path)
    output = tmp_path / "task.xml"
    assert main(["task-xml", "--config", str(config), "--output", str(output)]) == 0
    root = ET.fromstring(output.read_text(encoding="utf-16"))
    namespace = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    arguments = root.find("t:Actions/t:Exec/t:Arguments", namespace).text
    assert str(config) in arguments
    command = root.find("t:Actions/t:Exec/t:Command", namespace).text
    assert command.lower().endswith("pythonw.exe")


def test_cli_reports_bad_config(tmp_path, capsys):
    bad = tmp_path / "config.json"
    bad.write_text("{}", encoding="utf-8")
    assert main(["task-xml", "--config", str(bad), "--output", str(tmp_path / "t.xml")]) == 2
    assert "chei lipsa" in capsys.readouterr().err

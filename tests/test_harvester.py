import datetime
import urllib.parse

import pytest

from arxivdl.arxiv_api import ArxivApiError, build_url
from arxivdl.harvester import harvest_step, new_state
from test_arxiv_api import entry, feed, make_client


def params(url):
    return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)


def test_build_url_descending():
    assert params(build_url("cat:cs.GL", 0, 10, descending=True))["sortOrder"] == [
        "descending"
    ]


def test_new_state_covers_2000_to_until():
    state = new_state(datetime.date(2026, 12, 6))
    assert state == {
        "windows": [["2000-01-01", "2026-12-06"]],
        "offset": 0,
    }


def test_step_pages_descending_and_finishes():
    first = feed(3, 0, [entry("0101003", 1), entry("0101002", 1)])
    second = feed(3, 2, [entry("0101001", 1)])
    client, opener = make_client([first, second])
    state = new_state(datetime.date(2001, 12, 31))

    items, state, finished = harvest_step(client, "cs.GL", state, page_size=2)
    assert [i.arxiv_id for i in items] == ["0101003", "0101002"]
    assert state["offset"] == 2
    assert not finished

    items, state, finished = harvest_step(client, "cs.GL", state, page_size=2)
    assert [i.arxiv_id for i in items] == ["0101001"]
    assert finished
    assert state["windows"] == []
    assert params(opener.urls[1])["start"] == ["2"]
    assert params(opener.urls[0])["sortOrder"] == ["descending"]


def test_step_splits_window_newer_half_first():
    client, opener = make_client([feed(40000, 0, []), feed(1, 0, [entry("0107001", 1)])])
    state = new_state(datetime.date(2001, 12, 31))
    state["windows"] = [["2001-01-01", "2001-12-31"]]

    items, state, finished = harvest_step(client, "cs.GL", state, page_size=2)
    assert items == []
    assert not finished
    assert state["windows"] == [["2001-01-01", "2001-07-02"], ["2001-07-03", "2001-12-31"]]

    items, state, finished = harvest_step(client, "cs.GL", state, page_size=2)
    assert [i.arxiv_id for i in items] == ["0107001"]
    assert state["windows"] == [["2001-01-01", "2001-07-02"]]
    assert "200107030000" in params(opener.urls[1])["search_query"][0]


def test_step_single_day_over_cap_raises():
    client, _ = make_client([feed(40000, 0, [])])
    state = {"windows": [["2001-01-01", "2001-01-01"]], "offset": 0}
    with pytest.raises(ArxivApiError):
        harvest_step(client, "cs.GL", state)


def test_step_empty_page_before_total_raises():
    client, _ = make_client([feed(5, 2, [])])
    state = {"windows": [["2001-01-01", "2001-12-31"]], "offset": 2}
    with pytest.raises(ArxivApiError, match="pagina goala"):
        harvest_step(client, "cs.GL", state)


def test_step_skips_entries_before_2000():
    old = feed(1, 0, [entry("cs/9912001", 1, published="1999-12-30T10:00:00Z")])
    client, _ = make_client([old])
    items, _, finished = harvest_step(client, "cs.GL", new_state(datetime.date(2000, 1, 31)))
    assert items == []
    assert finished


def test_step_does_not_mutate_input_state():
    client, _ = make_client([feed(1, 0, [entry("0101001", 1)])])
    state = new_state(datetime.date(2001, 1, 31))
    harvest_step(client, "cs.GL", state)
    assert state == new_state(datetime.date(2001, 1, 31))


def test_step_on_finished_state_makes_no_request():
    client, opener = make_client([])
    items, state, finished = harvest_step(client, "cs.GL", {"windows": [], "offset": 0})
    assert finished and items == [] and opener.urls == []

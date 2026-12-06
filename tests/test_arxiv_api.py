import datetime
import urllib.parse

import pytest

from arxivdl.arxiv_api import (
    ArxivApiError,
    ArxivClient,
    ArxivForbidden,
    RateLimiter,
    build_search_query,
    build_url,
    harvest,
    parse_feed,
)

FEED_HEAD = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<feed xmlns="http://www.w3.org/2005/Atom"'
    ' xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"'
    ' xmlns:arxiv="http://arxiv.org/schemas/atom">'
    "<title>ArXiv Query</title>"
)


def entry(arxiv_id, version, published="2001-02-03T10:00:00Z", primary="cs.GL"):
    return (
        "<entry>"
        f"<id>http://arxiv.org/abs/{arxiv_id}v{version}</id>"
        f"<published>{published}</published>"
        "<updated>2005-06-07T10:00:00Z</updated>"
        "<title>A  Title\n  on two lines</title>"
        "<summary>abstract</summary>"
        "<author><name>Ada</name></author>"
        f'<arxiv:primary_category term="{primary}" scheme="http://arxiv.org/schemas/atom"/>'
        f'<category term="{primary}" scheme="http://arxiv.org/schemas/atom"/>'
        '<category term="cs.AI" scheme="http://arxiv.org/schemas/atom"/>'
        f'<link href="http://arxiv.org/abs/{arxiv_id}v{version}" rel="alternate" type="text/html"/>'
        f'<link title="pdf" href="http://arxiv.org/pdf/{arxiv_id}v{version}"'
        ' rel="related" type="application/pdf"/>'
        "</entry>"
    )


def feed(total, start, entries):
    return (
        FEED_HEAD
        + f"<opensearch:totalResults>{total}</opensearch:totalResults>"
        + f"<opensearch:startIndex>{start}</opensearch:startIndex>"
        + f"<opensearch:itemsPerPage>{len(entries)}</opensearch:itemsPerPage>"
        + "".join(entries)
        + "</feed>"
    ).encode("utf-8")


ERROR_FEED = (
    FEED_HEAD
    + "<opensearch:totalResults>1</opensearch:totalResults>"
    + "<entry><id>http://arxiv.org/api/errors#start_must_be_an_integer</id>"
    + "<title>Error</title><summary>start must be an integer</summary>"
    + "<author><name>arXiv api core</name></author></entry></feed>"
).encode("utf-8")


def test_search_query_uses_category_and_gmt_range():
    query = build_search_query(
        "cs.GL", datetime.date(2000, 1, 1), datetime.date(2000, 12, 31)
    )
    assert query == "cat:cs.GL AND submittedDate:[200001010000 TO 200012312359]"


def test_build_url_params():
    url = build_url("cat:cs.GL", start=2000, max_results=2000)
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    assert parsed.netloc == "export.arxiv.org"
    assert parsed.path == "/api/query"
    assert params["search_query"] == ["cat:cs.GL"]
    assert params["start"] == ["2000"]
    assert params["max_results"] == ["2000"]
    assert params["sortBy"] == ["submittedDate"]
    assert params["sortOrder"] == ["ascending"]


def test_build_url_rejects_page_over_2000():
    with pytest.raises(ValueError):
        build_url("cat:cs.GL", start=0, max_results=2001)


def test_parse_feed_entries():
    page = parse_feed(feed(1, 0, [entry("0101001", 3)]))
    assert page.total_results == 1
    assert page.start_index == 0
    item = page.entries[0]
    assert item.arxiv_id == "0101001"
    assert item.version == 3
    assert item.title == "A Title on two lines"
    assert item.primary_category == "cs.GL"
    assert item.categories == ("cs.GL", "cs.AI")
    assert item.published == datetime.date(2001, 2, 3)
    assert item.pdf_url == "http://arxiv.org/pdf/0101001v3"


def test_parse_feed_old_style_id():
    page = parse_feed(feed(1, 0, [entry("cs/9901001", 2)]))
    assert page.entries[0].arxiv_id == "cs/9901001"
    assert page.entries[0].version == 2


def test_parse_feed_error_raises():
    with pytest.raises(ArxivApiError, match="start must be an integer"):
        parse_feed(ERROR_FEED)


def test_parse_feed_malformed_xml_raises():
    with pytest.raises(ArxivApiError):
        parse_feed(b"<feed")


class FakeClock:
    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_rate_limiter_waits_between_calls():
    clock = FakeClock()
    limiter = RateLimiter(3, clock=clock.time, sleep=clock.sleep)
    limiter.wait()
    clock.now += 1
    limiter.wait()
    assert clock.sleeps == [pytest.approx(2)]


def test_rate_limiter_rejects_interval_below_3():
    with pytest.raises(ValueError):
        RateLimiter(2)


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_client(responses):
    clock = FakeClock()
    opener = FakeOpener(responses)
    limiter = RateLimiter(3, clock=clock.time, sleep=clock.sleep)
    return ArxivClient(limiter=limiter, opener=opener), opener


def test_client_403_raises_forbidden_without_retry():
    client, opener = make_client([ArxivForbidden("403"), feed(0, 0, [])])
    with pytest.raises(ArxivForbidden):
        client.query("cat:cs.GL", 0, 10)
    assert len(opener.urls) == 1


def test_harvest_pages_through_results():
    first = feed(3, 0, [entry("0101001", 1), entry("0101002", 1)])
    second = feed(3, 2, [entry("0101003", 1)])
    client, opener = make_client([first, second])
    items = list(
        harvest(
            client,
            "cs.GL",
            datetime.date(2001, 1, 1),
            datetime.date(2001, 12, 31),
            page_size=2,
        )
    )
    assert [i.arxiv_id for i in items] == ["0101001", "0101002", "0101003"]
    assert len(opener.urls) == 2


def test_harvest_splits_interval_over_cap():
    too_many = feed(40000, 0, [])
    left = feed(1, 0, [entry("0101001", 1)])
    right = feed(1, 0, [entry("0107001", 1)])
    client, opener = make_client([too_many, left, right])
    items = list(
        harvest(
            client,
            "cs.GL",
            datetime.date(2001, 1, 1),
            datetime.date(2001, 12, 31),
            page_size=2,
            cap=30000,
        )
    )
    assert [i.arxiv_id for i in items] == ["0101001", "0107001"]
    assert len(opener.urls) == 3


def test_harvest_skips_entries_before_2000():
    old = feed(1, 0, [entry("cs/9912001", 1, published="1999-12-30T10:00:00Z")])
    client, _ = make_client([old])
    items = list(
        harvest(client, "cs.GL", datetime.date(2000, 1, 1), datetime.date(2000, 1, 31))
    )
    assert items == []


def test_urllib_opener_maps_http_403(monkeypatch):
    import urllib.error

    from arxivdl import arxiv_api

    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", None, None)

    monkeypatch.setattr(arxiv_api.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ArxivForbidden):
        arxiv_api.urllib_opener("https://export.arxiv.org/api/query")
    assert len(calls) == 1


def test_urllib_opener_wraps_timeout(monkeypatch):
    from arxivdl import arxiv_api

    def fake_urlopen(request, timeout):
        raise TimeoutError("read timed out")

    monkeypatch.setattr(arxiv_api.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ArxivApiError):
        arxiv_api.urllib_opener("https://export.arxiv.org/api/query")


def test_harvest_empty_page_before_total_raises():
    first = feed(3, 0, [entry("0101001", 1)])
    empty = feed(3, 1, [])
    client, _ = make_client([first, empty])
    with pytest.raises(ArxivApiError, match="pagina goala"):
        list(
            harvest(
                client,
                "cs.GL",
                datetime.date(2001, 1, 1),
                datetime.date(2001, 12, 31),
                page_size=1,
            )
        )


def test_parse_feed_missing_primary_term_raises():
    bad = feed(1, 0, [entry("0101001", 1).replace('term="cs.GL" scheme', 'scheme', 1)])
    with pytest.raises(ArxivApiError):
        parse_feed(bad)


def test_rate_limiter_rejects_nan():
    with pytest.raises(ValueError):
        RateLimiter(float("nan"))

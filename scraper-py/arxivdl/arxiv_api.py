import datetime
import http.client
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import NamedTuple

API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "arxiv-cs-downloader/0.1"
MAX_PAGE_SIZE = 2000
MAX_RESULTS_PER_QUERY = 30000
MIN_INTERVAL_SECONDS = 3
EARLIEST_DATE = datetime.date(2000, 1, 1)
TIMEOUT_SECONDS = 120

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
    "arxiv": "http://arxiv.org/schemas/atom",
}
ERROR_ID_PREFIX = "http://arxiv.org/api/errors"
ABS_PREFIX_RE = re.compile(r"^https?://arxiv\.org/abs/")
VERSION_RE = re.compile(r"^(?P<id>.+?)v(?P<version>\d+)$")


class ArxivApiError(RuntimeError):
    pass


class ArxivForbidden(ArxivApiError):
    pass


class Entry(NamedTuple):
    arxiv_id: str
    version: int
    title: str
    published: datetime.date
    updated: datetime.date
    primary_category: str
    categories: tuple
    pdf_url: str


class FeedPage(NamedTuple):
    total_results: int
    start_index: int
    entries: list


def build_search_query(category, start_date, end_date):
    return (
        f"cat:{category} AND submittedDate:"
        f"[{start_date:%Y%m%d}0000 TO {end_date:%Y%m%d}2359]"
    )


def build_url(search_query, start, max_results):
    if not 0 < max_results <= MAX_PAGE_SIZE:
        raise ValueError(f"max_results intre 1 si {MAX_PAGE_SIZE}")
    if start < 0 or start + max_results > MAX_RESULTS_PER_QUERY:
        raise ValueError(f"fereastra depaseste {MAX_RESULTS_PER_QUERY} rezultate")
    params = {
        "search_query": search_query,
        "start": start,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "ascending",
    }
    return f"{API_URL}?{urllib.parse.urlencode(params)}"


def _text(element, path):
    found = element.find(path, NS)
    if found is None or found.text is None:
        raise ArxivApiError(f"element lipsa: {path}")
    return " ".join(found.text.split())


def _date(value):
    try:
        return datetime.date.fromisoformat(value[:10])
    except ValueError as exc:
        raise ArxivApiError(f"data invalida: {value}") from exc


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ArxivApiError(f"numar invalid: {value}") from exc


def _split_version(url):
    match = VERSION_RE.match(ABS_PREFIX_RE.sub("", url))
    if not match:
        raise ArxivApiError(f"identificator fara versiune: {url}")
    return match.group("id"), int(match.group("version"))


def _parse_entry(node):
    pdf_url = None
    alternate = None
    for link in node.findall("atom:link", NS):
        if link.get("title") == "pdf":
            pdf_url = link.get("href")
        elif link.get("rel") == "alternate":
            alternate = link.get("href")
    if pdf_url is None or alternate is None:
        raise ArxivApiError("intrare fara link pdf sau abs")
    arxiv_id, version = _split_version(alternate)
    primary = node.find("arxiv:primary_category", NS)
    if primary is None or not primary.get("term"):
        raise ArxivApiError(f"{arxiv_id}: primary_category lipsa")
    return Entry(
        arxiv_id=arxiv_id,
        version=version,
        title=_text(node, "atom:title"),
        published=_date(_text(node, "atom:published")),
        updated=_date(_text(node, "atom:updated")),
        primary_category=primary.get("term"),
        categories=tuple(c.get("term") for c in node.findall("atom:category", NS)),
        pdf_url=pdf_url,
    )


def parse_feed(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ArxivApiError(f"XML invalid: {exc}") from exc
    nodes = root.findall("atom:entry", NS)
    for node in nodes:
        if _text(node, "atom:id").startswith(ERROR_ID_PREFIX):
            raise ArxivApiError(_text(node, "atom:summary"))
    start_node = root.find("opensearch:startIndex", NS)
    return FeedPage(
        total_results=_int(_text(root, "opensearch:totalResults")),
        start_index=_int(start_node.text) if start_node is not None else 0,
        entries=[_parse_entry(node) for node in nodes],
    )


class RateLimiter:
    def __init__(self, interval, clock=time.monotonic, sleep=time.sleep):
        if not interval >= MIN_INTERVAL_SECONDS:
            raise ValueError(f"interval minim {MIN_INTERVAL_SECONDS} secunde")
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self.last = None

    def wait(self):
        if self.last is not None:
            remaining = self.interval - (self.clock() - self.last)
            if remaining > 0:
                self.sleep(remaining)
        self.last = self.clock()


def urllib_opener(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise ArxivForbidden(f"HTTP 403 pentru {url}") from exc
        raise ArxivApiError(f"HTTP {exc.code} pentru {url}") from exc
    except urllib.error.URLError as exc:
        raise ArxivApiError(f"retea: {exc.reason}") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ArxivApiError(f"retea: {exc}") from exc


class ArxivClient:
    def __init__(self, limiter, opener=urllib_opener):
        self.limiter = limiter
        self.opener = opener

    def query(self, search_query, start, max_results):
        url = build_url(search_query, start, max_results)
        self.limiter.wait()
        return parse_feed(self.opener(url))


def harvest(
    client,
    category,
    start_date,
    end_date,
    page_size=MAX_PAGE_SIZE,
    cap=MAX_RESULTS_PER_QUERY,
):
    start_date = max(start_date, EARLIEST_DATE)
    if start_date > end_date:
        return
    search_query = build_search_query(category, start_date, end_date)
    page = client.query(search_query, 0, page_size)
    if page.total_results > cap:
        if start_date == end_date:
            raise ArxivApiError(f"{category} {start_date}: peste {cap} rezultate/zi")
        middle = start_date + (end_date - start_date) // 2
        yield from harvest(client, category, start_date, middle, page_size, cap)
        yield from harvest(
            client,
            category,
            middle + datetime.timedelta(days=1),
            end_date,
            page_size,
            cap,
        )
        return
    offset = 0
    while True:
        for item in page.entries:
            if item.published >= EARLIEST_DATE:
                yield item
        offset += len(page.entries)
        if offset >= page.total_results:
            return
        if not page.entries:
            raise ArxivApiError(
                f"{category} {start_date}..{end_date}: pagina goala la {offset}"
                f" din {page.total_results}"
            )
        page = client.query(search_query, offset, min(page_size, cap - offset))

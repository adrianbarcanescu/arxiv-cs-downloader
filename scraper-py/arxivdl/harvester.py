import datetime

from arxivdl.arxiv_api import (
    EARLIEST_DATE,
    MAX_PAGE_SIZE,
    MAX_RESULTS_PER_QUERY,
    ArxivApiError,
    build_search_query,
)


def new_state(until):
    return {"windows": [[EARLIEST_DATE.isoformat(), until.isoformat()]], "offset": 0}


def harvest_step(
    client,
    category,
    state,
    page_size=MAX_PAGE_SIZE,
    cap=MAX_RESULTS_PER_QUERY,
):
    windows = [list(window) for window in state["windows"]]
    offset = state["offset"]
    if not windows:
        return [], {"windows": [], "offset": 0}, True

    start = datetime.date.fromisoformat(windows[-1][0])
    end = datetime.date.fromisoformat(windows[-1][1])
    search_query = build_search_query(category, start, end)
    page = client.query(
        search_query, offset, min(page_size, cap - offset), descending=True
    )

    if offset == 0 and page.total_results > cap:
        if start == end:
            raise ArxivApiError(f"{category} {start}: peste {cap} rezultate pe zi")
        middle = start + (end - start) // 2
        windows[-1] = [start.isoformat(), middle.isoformat()]
        windows.append([(middle + datetime.timedelta(days=1)).isoformat(), end.isoformat()])
        return [], {"windows": windows, "offset": 0}, False

    offset += len(page.entries)
    if offset >= page.total_results:
        windows.pop()
        offset = 0
    elif not page.entries:
        raise ArxivApiError(
            f"{category} {start}..{end}: pagina goala la {offset}"
            f" din {page.total_results}"
        )

    items = [item for item in page.entries if item.published >= EARLIEST_DATE]
    return items, {"windows": windows, "offset": offset}, not windows

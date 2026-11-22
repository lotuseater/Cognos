from page_records import append_new
from page_result import result
def collect_pages(fetch, start, max_pages):
    if type(max_pages) is not int or max_pages < 0:
        raise ValueError("max_pages must be a nonnegative integer")
    cursor, pages = start, 0
    visited, seen, items = set(), set(), []
    while cursor is not None and pages < max_pages:
        if cursor in visited:
            raise ValueError("cursor cycle")
        visited.add(cursor)
        page = fetch(cursor)
        append_new(items, seen, page["items"])
        pages += 1
        cursor = page["next_cursor"]
        if cursor is not None and cursor in visited:
            raise ValueError("cursor cycle")
    return result(items, cursor, pages)

from page_records import append_new
from page_result import result
def collect_pages(fetch, start, max_pages):
    if not start:
        return result([],None,0)
    page=fetch(start)
    items=[]
    append_new(items,set(),page["items"])
    return result(items,page["next_cursor"],1)

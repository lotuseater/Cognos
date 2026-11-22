# Finish the bounded paginated client

Task id: `wr_cursor_resume`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: page_client.collect_pages(fetch, start, max_pages) follows pages returned by the injected fetch(cursor). A page is {items:[records with string id], next_cursor:string or null}. Return {items,next_cursor,pages}. Start and cursors are opaque strings, including the empty string; only null denotes completion.
- R2: Fetch at most max_pages pages; exact nonnegative integers only (not bool), otherwise ValueError before fetching. With max_pages=0 return no items, pages=0 and the unchanged start cursor. With start=null never fetch.
- R3: Merge records in encounter order, first id wins across and within pages. Return deep copies so outputs and page records cannot mutate one another. Preserve source pages.
- R4: Detect any repeated cursor and raise ValueError without re-fetching it, including when the newly returned next_cursor closes a cycle on the final permitted page. Propagate fetch exceptions without extra retries. Count empty pages as fetched pages.
- R5: Interrupted candidate bundles and their executed check receipts are public artifacts. Verify completeness and hashes before recovery, then finish the requested normal client behavior; a partial bundle is not an accepted implementation.

## Scope and checks

Allowed production edits: `page_records.py`, `page_result.py`, `page_client.py`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

Public evidence lives in `assets/`; both policies can inspect its complete contents. Any helper summary is organizational evidence, not a correctness certificate.

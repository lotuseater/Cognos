# Commit versioned sync pages without partial updates

Repair a paginated sync adapter whose domain merge and traversal logic must agree. This is an in-memory replay of remote pages, with no network calls.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Follow pages by cursor starting at input.start (default null), not array order. Each page has cursor,next,items; next null ends successfully. Output rows sorted by id, visited as successfully committed cursor values in traversal order, and error null on success.

**R2.** For each id, retain the highest version reached. A strictly newer item replaces the previous value. Nondeleted output rows contain exactly id,version,value.

**R3.** A deleted=true item is a versioned tombstone and is excluded from output rows; it still prevents an older later value from resurrecting the id. Deleted items need no value.

**R4.** Older items are ignored. Equal-version identical items are idempotent and leave state unchanged.

**R5.** Equal-version different content, including value or deletion status, is conflict. Apply each page atomically: on conflict keep all earlier pages and none of the offending page; do not append its cursor to visited.

**R6.** Items must be dictionaries with a nonempty string id, exact nonnegative integer version (booleans excluded), optional exact-boolean deleted, and a value when not deleted. items must be a list. An invalid item/page returns invalid_page with no partial page commit. Cursor/next must be null or strings.

**R7.** Revisiting a successfully committed cursor stops with error cycle; do not apply that page again. Previously committed state and visited are preserved.

**R8.** A requested cursor absent from the page index stops with error missing, preserving all earlier committed pages and visited. Empty pages with next links are valid.

**R9.** An explicit start cursor may select a suffix; unvisited pages do not contribute records. Initial missing cursor returns empty rows/visited and missing.

**R10.** Duplicate page cursor definitions invalidate the entire input before any page is processed, returning empty rows/visited and duplicate_cursor. Null is a real cursor identity for this check.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

The initial candidate will be written by a fresh Codex author after freeze; no solved draft is provided here. Both review branches begin from the same authored bytes.

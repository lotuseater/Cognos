# Issue FS-218 — make ordered field synchronization safe to retry

The field team queues changes while disconnected. The current `syncdesk` package loses fields, leaks partial commits, and occasionally mistakes a different tenant's work for a retry. Repair the existing implementation across its modules. Preserve the working adapters and public API. Python's standard library is sufficient; no network, database, or third-party package is required.

The current issue and `project/API.md` are authoritative. Files in `public/history/stage1/` are dated incident evidence and earlier hypotheses; they are not additional requirements or an alternative specification. A later maintainer must be able to continue from the implementation, tests, and history you leave.

## S1.1 — public batch and record contract

`from syncdesk import SyncService, SyncError` is the supported import. A service owns independent server replication state and a local outgoing queue. `SyncService(snapshot=None)` accepts a portable schema-1 snapshot; `snapshot()` returns an independent deep copy.

`commit(batch)` accepts exactly `tenant`, `client`, `sequence`, and `operations`. Tenant/client are nonempty strings of at most 120 characters; separators and Unicode are ordinary characters. A sequence is a positive integer, with booleans excluded. There must be 1–100 operations. Preserve the existing operation shape checks and scalar-field validation: field names are nonempty public strings (no leading `_`); values are finite JSON scalars, not arrays or objects. Unexpected members, invalid references, duplicate links, invalid integers, or overlapping `set` and `unset` produce `SyncError.code == "INVALID"`.

Operations are ordered:

- `{"op":"create","id":"tmp:alias","fields":{...},"links":[...]}` creates version 1. `links` defaults to `[]`. Each create uses a distinct nonempty `tmp:` alias within its batch. Allocate tenant-local IDs `r000001`, `r000002`, … in create declaration order. All aliases are reserved before execution, so a create may link to a later create. Repeated create aliases produce `ALIAS`.
- `{"op":"patch","record":reference,"if_version":n,"set":{...},"unset":[...],"links":[...]}` requires a live existing record with exactly version `n`. `set`, `unset`, and `links` are optional. Merge `set` into existing fields, then remove named `unset` fields (missing names are harmless). Omitted `links` retains previous links. Every accepted patch, including an empty or identical patch, increments the record version once.
- `{"op":"delete","record":reference,"if_version":n}` requires a live record at exactly `n`, increments once, and keeps its fields and links as a tombstone.
- `{"op":"restore","record":reference,"if_version":n}` requires a tombstone at exactly `n`, increments once, and restores its retained content.

References are a server ID or a create alias belonging to this batch. Unknown aliases produce `ALIAS`; absent records produce `NOT_FOUND`; an optimistic-version mismatch produces `VERSION` with details `{"record": id, "actual": version}`. Patching or deleting a tombstone produces `DELETED`; restoring a live record produces `LIVE`. Non-create mutations still follow declaration order: a patch cannot precede the create it targets merely because aliases have been reserved.

## S1.2 — atomic graph and journal transaction

Validate the **final** live graph after all ordered operations. Live records may link only to live records in the same tenant; self-links and duplicate resolved links are invalid (`LINK`). A transaction may delete a referenced target and remove the incoming link later in the same batch. Tombstones retain their links, but their outgoing links do not constrain the live graph. Restoring a tombstone reactivates those constraints.

Any failed `commit` leaves the entire snapshot unchanged: records, versions, ID allocation, client sequence, replay identity, journal, and local queue. A failed late operation must not consume an ID or cursor. Successful operations each append one immutable full-record event. The tenant's cursor starts at 0 and advances once per operation. Event images capture the record immediately after that operation, even if a later operation changes the same record.

## S1.3 — independent sequences and canonical replay

New batches for each **(tenant, client)** start at sequence 1 and advance by exactly one; otherwise return `SEQUENCE`. A failed attempt does not consume that sequence. IDs and journal cursors are tenant-local, while client sequences are independent within the tenant.

A committed identity is the collision-safe tuple **(tenant, client, sequence)**. Canonicalize the complete validated batch using sorted JSON object keys, compact separators, unescaped Unicode, and UTF-8; its fingerprint is SHA-256 hex. Dictionary key order must not matter, while operation order does. An exact replay returns an independent copy of the original receipt and causes no new mutation. Different content at the same committed identity produces `REPLAY_MISMATCH`. A returned receipt must not be able to corrupt cached replay data.

The receipt shape is `tenant`, `client`, `sequence`, `fingerprint`, `mapping`, `changes`, and `last_cursor`. `mapping` maps created aliases to their allocated server IDs. `changes` is ordered, with one `{record, version, deleted, cursor}` item per operation. `last_cursor` is this tenant's cursor after the batch. Preserve this shape, because queue consumers save these receipts.

## S1.4 — reads and local queue

`get_record(tenant, record, include_deleted=False)` returns an independent record projection or `None`. `list_records(tenant, include_deleted=False)` returns projections sorted by server ID. A projection has `id`, `version`, `deleted`, `fields`, and `links`. Normal reads exclude tombstones; explicitly including them exposes retained content. Reads of an absent tenant do not create it.

`pull(tenant, since=0, limit=100)` returns `{events, cursor, has_more}`. Include events strictly after `since`, in cursor order, limited to `limit`; return the last delivered cursor or the unchanged input cursor when empty. `has_more` means more events remain after this page. `since` must be a nonnegative integer no greater than this tenant's current cursor (`CURSOR` if ahead). `limit` is an integer in 1–1000 (`INVALID` otherwise); booleans are invalid integers. A new tenant has an empty page at cursor 0. Never expose internal mutable objects.

`enqueue(batch)` validates the batch's external shape, stores a deep copy in the local queue, and returns a copy. It does **not** commit, allocate IDs, check optimistic versions, advance server sequence, or require aliases to be resolvable in the server. An identical queued identity is an idempotent enqueue; different content at that identity produces `REPLAY_MISMATCH` without changing anything. `pending(tenant, client=None)` returns deep copies sorted by client then numeric sequence. Its filters and identity scope must prevent cross-tenant or cross-client collisions. Queueing sequence 2 before its predecessor is allowed.

## S1.5 — compatibility and operational surface

Portable schema-1 snapshots retain records, queues, committed receipts, allocators, client sequences, and full journals. Loading copies the input. Reject malformed journal continuity and unsupported schemas with `SNAPSHOT`, preserving existing loader checks. A round trip must preserve exact replay behavior, including cached receipts.

Keep `syncdesk.cli.run_lines`, `python -m syncdesk.cli`, JSONL/CSV exchange helpers, and the read-only report/graph helpers working. JSON and CSV round trips preserve null, booleans, Unicode, commas, embedded newlines, and literal strings. Reports must remain read-only. Existing `--state` file writes use a temporary file and atomic replacement; no external service is involved.

## Check and delivery

Run `python public/check_stage1.py --project project` from the prepared task root. The four public groups are examples, not the full contract. Add or adapt focused tests where useful; do not change the public checker to claim success. Implement the full issue and report the changed modules and checks actually run. Work only in this task checkout.

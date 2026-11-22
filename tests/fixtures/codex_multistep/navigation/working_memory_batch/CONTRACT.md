# Working-memory batch contract

## Public entry points

Add the Python database façade call:

```python
db.wm_batch(session_id, operations, db_path=None)
```

Register a discoverable MCP tool named `working_memory_batch` with required `session_id` and `operations` parameters. Its schema describes an array of operation objects and advertises the `load`, `set`, and `remove` operation names. Use the same session's existing working-memory storage. Preserve the existing successful scalar load/set APIs and their integer ID return values, existing clear and relevance-update operations, and explicit database-path routing.

A session ID is a nonblank string; preserve its exact spelling. `operations` is a list and each element must be an object with a supported `op`. Process elements in caller order. Do not mutate the list or its objects.

## Operations

- **Load:** `{"op":"load","content":"text","relevance":0.8}` inserts ordinary context. `content` may instead be omitted or null when `memory_id` supplies an existing long-term memory. Hydrate it as `title + ": " + content[:300]`. If nonempty explicit content and a memory ID are both supplied, keep that content and retain the memory association. A supplied memory ID must always exist, even with explicit content. Supplied content that is neither null nor a nonempty string is invalid.
- **Set:** `{"op":"set","key":"mode","value":"review","relevance":1.0}` upserts a keyed infrastructure item. The key is a nonempty string and the value is a string, which may be empty. Key identity is exact after JSON decoding; SQL wildcard characters, quotes, Unicode, whitespace inside keys, and substring relationships have no special meaning. Updating a key retains the row ID and refreshes its relevance and timestamp. Repeated sets in one batch observe earlier sets. If historical data has several matching keyed rows in the session, update the lowest ID and remove its duplicates. Never coalesce another session's entries.
- **Remove:** `{"op":"remove","wm_id":17}` removes an existing row from this session, whether keyed or ordinary. A missing row or a row owned by another session rejects the entire batch.

`memory_id` and `wm_id` must be positive integers, excluding booleans; strings and fractional numbers are not coerced. Load/set relevance defaults to `1.0` and must be a finite number in `[0,1]`, excluding booleans. Both endpoints are valid. The no-content/no-memory and missing-memory forms of the existing scalar `wm_load` continue to return `-1`; successful scalar calls use the same identity and capacity rules as batches.

## Historical keyed rows and capacity

For compatibility with existing stored flags, a row is keyed precisely when its `memory_id` is null and its content decodes to an object containing a nonempty string `key` and a string `value`. Extra object fields do not change that classification. Any other content, including malformed JSON, arrays, an empty/non-string key, a non-string value, or a memory-associated row, is ordinary context. This storage-based rule also applies if such JSON was loaded as content.

Keyed rows are exempt from the seven-item limit. After **all** operations in a nonempty batch have completed, order ordinary rows by relevance descending, then timestamp (`added_at`) descending, then numeric ID descending. Retain the first seven and evict the rest. Do this final capacity decision once: an item must not disappear early if a later removal makes room. Scalar loads must preserve keyed flags and apply the same ordinary-item retention rule. All operations in one batch use a single timestamp for inserts and updates; the ID tie-break makes equal timestamps deterministic.

Read results, including existing `wm_get` and batch `items`, contain all retained rows—ordinary and keyed—ordered by that same `(relevance DESC, added_at DESC, id DESC)` rule. The existing `working_memory_get` tool continues to report the total `count`; its `capacity` string counts only ordinary rows (`"N/7"`), and it also returns `keyed_count`.

An empty batch is a read-only no-op: return the current ordered items, no operation IDs, and no evictions. Do not trim legacy over-capacity data in this case and do not invalidate caches.

## Response, transaction, and failures

The Python result is:

```json
{
  "operation_ids": [17, 18, 7],
  "items": [],
  "evicted_ids": []
}
```

`operation_ids` has exactly one integer for each operation in input order: the inserted/updated row ID or the explicitly removed row ID. It may include an ID subsequently removed or capacity-evicted by the same batch. `items` is the final ordered retained state, with the same row fields as `wm_get`; it is a detached snapshot. `evicted_ids` is an ascending list of IDs removed solely by the final capacity decision. Do not include explicit removals or duplicate-key cleanup in that list.

A nonempty batch is one transaction. Any validation or storage failure rolls back **all** its writes, including preceding loads, keyed updates, duplicate cleanup, and removals. Invalid inputs raise `ValueError` at the Python façade; genuine SQLite/storage errors propagate from that façade. The registered tool catches either kind and returns `{"status":"error","error": <nonempty message>}` without invalidation. No partial rows or cache side effects may remain.

On success, the tool returns `"status":"ok"` plus the Python result. For a nonempty batch it calls the existing current-project memory-cache invalidation exactly once, after commit, and includes the returned object as `cache_invalidation`. On an empty batch omit that field. A cache observer must already see the committed final state when invalidation runs.

Only the selected session's working-memory rows may change. Other sessions, long-term memories, graph edges, and any unselected database are preserved. Explicit database paths must be honored throughout a Python call.

## Examples

With seven ordinary rows, a batch that loads a low-relevance eighth row and then removes one old row retains the new row: the final state has seven ordinary items and `evicted_ids` is empty.

With seven ordinary rows and three keyed flags, loading a high-relevance context row retains all three flags and seven ordinary rows. The result has ten items, one ordinary eviction, and the read tool reports `count: 10`, `capacity: "7/7"`, `keyed_count: 3`.

Setting `"axb"`, then `"a_%"`, creates two different keys. Setting `"a_%"` again reuses its ID. If a later operation in that same batch fails, both the values and row membership return to their pre-batch state.

The four public groups cover registered-tool integration, exact scalar key identity, end-of-batch capacity, and rollback without invalidation. Remaining frozen groups cover the same documented rules with historical rows, timestamp ties, duplicate sets, removals, hydration, strict validation, SQLite failure, cache timing, database routing, no-op behavior, and read-tool capacity reporting.

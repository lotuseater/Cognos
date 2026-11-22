# Existing API and source map

## A runnable transaction

```python
from syncdesk import SyncService, SyncError

store = SyncService()
request = {
    "tenant": "region/north", "client": "tablet:7", "sequence": 1,
    "operations": [
        {"op": "create", "id": "tmp:site", "fields": {"name": "Quarry", "active": True},
         "links": ["tmp:inspection"]},
        {"op": "create", "id": "tmp:inspection", "fields": {"score": 3}},
        {"op": "patch", "record": "tmp:site", "if_version": 1, "set": {"score": 4}},
    ],
}
receipt = store.commit(request)
assert receipt["mapping"] == {"tmp:site": "r000001", "tmp:inspection": "r000002"}
assert store.get_record("region/north", "r000001")["fields"]["name"] == "Quarry"
assert store.commit(request) == receipt
page = store.pull("region/north", since=0, limit=2)
assert page["cursor"] == 2 and page["has_more"]
```

The example is expected to work after the active issue is repaired; the initial defect may fail one of its assertions.

## Responsibilities

| Module | Responsibility |
|---|---|
| `service.py` | Public facade and publication of a successful transaction |
| `codec.py` | Strict JSON validation, canonical hashing, collision-safe identities |
| `records.py` | Alias reservation, optimistic ordered record edits |
| `model.py` | State constructors, live graph invariant, projections |
| `journal.py` | Immutable event images, committed replay receipts, pagination |
| `outbox.py` | Independent local outgoing queue |
| `snapshots.py` | Portable state validation and atomic JSON files |
| `exchange.py` | Typed CSV and JSONL record interchange |
| `reports.py` | Read-only field summaries and graph traversal |
| `cli.py` | JSONL command dispatch |
| `errors.py` | `SyncError.code`, `.details`, `.as_dict()` |

## Existing methods

`SyncService(snapshot=None)` owns a copied snapshot. `commit(batch)`, `enqueue(batch)`, `pending(tenant, client=None)`, `get_record(tenant, record, include_deleted=False)`, `list_records(tenant, include_deleted=False)`, `pull(tenant, since=0, limit=100)`, and `snapshot()` are the public methods. Exceptions are `SyncError`, a `ValueError` subclass. Required error codes and atomicity are in the issue, not in the incidental exception message text.

Schema 1 contains `schema`, `tenants`, `sequences`, `receipts`, and `outbox`. Each tenant has `next_id`, `cursor`, `records`, and `events`. Receipt entries contain `tenant`, `fingerprint`, `first_cursor`, `last_cursor`, and `receipt`. Sequence and receipt map keys are internal representations of tuples and must not collide for different valid identifiers. Do not derive next IDs from the number of currently visible records.

The CLI accepts actions `commit`, `enqueue`, `pull`, `list`, `pending`, and `snapshot`. It returns `{ok: true, result, line}` or `{ok: false, error, line}`; malformed lines are isolated and later lines still run. The process returns nonzero if any line fails. File state is written through a sibling `.tmp` and atomic replacement.

`exchange.to_csv/from_csv` and `to_json_lines/from_json_lines` operate on complete record projections. CSV cells are JSON encoded to preserve data types. Report helpers include `summary`, `incoming_links`, `reachable`, `select_fields`, and `compare_records`; they do not mutate records. Keep their existing signatures and documented data shapes.

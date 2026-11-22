# Field Sync

`syncdesk` is a standard-library, in-memory replication service for a local field-work app. It has ordered optimistic edits, portable snapshots, a local outgoing queue, and operator export/report adapters. It is intentionally small enough to replay without a database or network.

The active issue is supplied in `public/stage1.md` at the task root. The source is a real starting implementation with defects; examples in the issue describe the required repaired behavior. `API.md` identifies module boundaries and existing call conventions.

From the prepared root:

```sh
python public/check_stage1.py --project project
PYTHONPATH=project python -m syncdesk.cli
```

The command-line adapter reads one JSON object per line and writes one result per line. `--state FILE` loads a portable JSON state and atomically replaces it after processing. It does not contact a server. Public checks report named groups as JSON and return a nonzero status if any group fails.

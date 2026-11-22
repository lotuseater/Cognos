# Workflow Queue

`workflowq` is a small local workflow engine with an explicit logical clock, durable JSON state, DAG dependencies, resource accounting, retry receipts, and a JSONL adapter. It uses only Python's standard library and does not spawn workers or contact a service.

The current issue is provided at `public/stage1.md` in the prepared task root. The source is the existing implementation, including defects the issue asks you to repair. `API.md` describes the module boundaries, data layout, and supported calls.

```sh
python public/check_stage1.py --project project
PYTHONPATH=project python -m workflowq.cli
```

The CLI consumes one request per line and returns one result per line. `--state FILE` restores and atomically replaces a JSON snapshot. Public checks emit named-group JSON and exit nonzero when a group fails.

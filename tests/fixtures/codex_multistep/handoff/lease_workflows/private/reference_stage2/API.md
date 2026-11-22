# Existing workflow API

## Runnable sequence

```python
from workflowq import Engine, WorkflowError

engine = Engine(capacity={"cpu": 2, "gpu": 1})
engine.submit("nightly/east", [
    {"id": "fetch", "resources": {"cpu": 1}, "max_attempts": 3, "retry_delay": 4},
    {"id": "render", "depends": ["fetch"], "resources": {"cpu": 1, "gpu": 1}},
    {"id": "index", "depends": ["fetch"], "resources": {"cpu": 1}},
])
first = engine.claim("worker:1", now=0)[0]
failed = engine.fail(first["token"], {"code": "temporary"}, now=1)
assert failed["available_at"] == 5
second = engine.claim("worker:2", now=5)[0]
engine.complete(second["token"], {"files": 12}, now=6)
children = engine.claim("worker:2", now=6, limit=2)
assert [lease["job"] for lease in children] == ["render", "index"]
assert engine.fail(first["token"], {"code": "temporary"}, now=0) == failed
```

The last assertion demonstrates the required historical outcome receipt, not a current job view. The initial defective code may fail it.

## Modules

| Module | Responsibility |
|---|---|
| `engine.py` | Public calls, transaction publication, read-only reports |
| `transitions.py` | Ordered staged-state job transitions and administrative batches |
| `codec.py` | JSON values, job validation, opaque token encoding |
| `graph.py` | Stable topological order, dependencies, layers, ancestors/descendants |
| `resources.py` | Derived usage, available capacity, fit tests |
| `model.py` | State layout, projections, ownership/clock validation |
| `receipts.py` | Active-token ownership and original settled outcome receipts |
| `audit.py` | Immutable events, pagination, event counters |
| `snapshots.py` | State validation and atomic local JSON files |
| `cli.py` | JSONL dispatch and line-local error reporting |
| `errors.py` | `WorkflowError.code`, `.details`, `.as_dict()` |

## Method signatures

Mutations are `submit(workflow, jobs, now=0)`, `claim(worker, now, limit=1)`, `complete(token, result, now)`, `fail(token, error, now)`, `cancel(workflow, job, now)`, and `apply(commands, now)`. Consult the issue for return shapes, exact ordering, transaction boundaries, and exception codes.

Queries are `get_job(workflow, job)`, `list_jobs(workflow=None, status=None)`, `events(since=0, limit=100)`, `resources()`, `explain(workflow, job)`, `summary()`, `workflow_report(workflow)`, `outcome_history(workflow, job)`, and `snapshot()`. Query outputs are copies. Job projections expose input fields plus `workflow`, `status`, `attempts`, `available_at`, `active`, `result`, and `last_error`; the internal `order` ordinal is omitted.

Schema 1 has top-level `schema`, `capacity`, `clock`, `next_order`, `next_token`, `workflows`, `outcomes`, and `events`. Each workflow contains `jobs`; each job's `active` is `None` or an object with token, worker, and claim time. Outcome entries contain kind (`complete` or `fail`), copied value, and the original job receipt. An audit event contains sequence, time (`at`), workflow/job identity, event type, attempt count, and details.

The CLI supports submit, claim, complete, fail, cancel, apply, events, list, summary, report, history, and snapshot. It returns `{ok, result, line}` or `{ok, error, line}`. File writes use a sibling `.tmp` file and atomic replacement. CLI errors do not stop later request lines.

`graph.layers(specifications)` groups a validated DAG by dependency depth in declaration order; it does not promise simultaneous resource eligibility. `graph.upstream(specifications, target)` returns ancestors in stable topological order. Report methods preserve their existing data shapes and return isolated values.

# Issue WQ-144 — make the durable local runner deterministic and transactional

Our local runner has enough public surface for a small workflow service, but real replay traces show scheduling, retry, and rollback defects. Repair `workflowq` while preserving its API, portable state, and support tooling. The authoritative requirements are this issue and `project/API.md`. Historical support files in `public/history/stage1/` are evidence with dates and uncertainty, not a substitute for the current contract.

Use only standard-library Python. There is no external server, worker process, wall-clock dependency, or database. All times are explicit integers supplied by the caller.

## S1.1 — workflow submission and state

Import `Engine` and `WorkflowError` from `workflowq`. `Engine(capacity=None, snapshot=None)` uses `{"cpu": 2, "gpu": 1}` when no capacity is supplied. Capacity is a mapping from nonempty resource names to nonnegative integer quantities, excluding booleans. A snapshot restores its own capacity; passing a different capacity while restoring produces `SNAPSHOT`.

`submit(workflow, jobs, now=0)` atomically creates a new workflow and returns `{workflow, jobs: [job_ids_in_declaration_order]}`. Workflow/job identifiers are nonempty strings of at most 120 characters; separators and Unicode have no special scoping meaning. Job IDs are unique within a workflow. A workflow cannot be submitted twice (`DUPLICATE`). A submission must have at least one job.

Each job accepts `id`, `depends`, `resources`, `priority`, `max_attempts`, `retry_delay`, and `payload`, with no unexpected members. Defaults are `depends=[]`, `resources={"cpu":1}`, `priority=0`, `max_attempts=1`, `retry_delay=0`, and `payload=None`. Dependencies are distinct job IDs in this same submission; forward declarations are allowed. Missing dependencies produce `DEPENDENCY`; duplicate IDs produce `DUPLICATE`; any dependency cycle, including a self-cycle, produces `CYCLE`. Requested resources must be positive integers and fit the engine's capacity even in isolation (`CAPACITY` otherwise). `priority` is an integer of either sign; `max_attempts` is positive; `retry_delay` is nonnegative; booleans never count as integers. Payloads and outcomes must be finite JSON values, including nested arrays and objects with string keys (`INVALID` otherwise).

Jobs initially have status `pending`, attempts 0, `available_at=now`, no active token, result `None`, and last error `None`. Preserve declaration order globally across submissions using a durable ordinal. Each submitted job emits an audit event in declaration order. No invalid submission consumes order numbers or emits events.

## S1.2 — deterministic claiming and resources

`claim(worker, now, limit=1)` returns a list of lease projections. Worker follows identifier validation; `limit` is an integer in 1–100. A job is eligible only when it is pending, `available_at <= now`, and **all** dependencies succeeded. Failed or cancelled dependencies do not satisfy it. Order eligible jobs by descending priority, then global declaration order, then job ID. Priority does not reorder dependencies or make an ineligible job eligible.

Resource usage is the sum of all currently running jobs across workflows. Traverse eligible jobs greedily in the specified order, choosing those that fit the remaining resources until `limit` is reached. Skip an eligible job that cannot currently fit and continue scanning; do not block smaller or differently resourced jobs behind it. Resource-free jobs (`resources={}`) are allowed.

For each selected job, increment attempts once, change to running, allocate a new collision-safe opaque token, remember its worker and claim time, and emit `claimed`. The lease projection includes `token`, `workflow`, `job`, `attempt`, `worker`, and a copied payload. Tokens distinguish workflow, job, attempt, and a durable monotonically allocated serial; snapshot restart must not repeat an issued token. A worker's returned payload must not alias durable state.

## S1.3 — completion, retries, and receipt identity

`complete(token, result, now)` settles only the active owner of that attempt. It clears the active token, releases resources, sets status `succeeded`, saves a copied JSON result, clears last error, and emits `succeeded`.

`fail(token, error, now)` also clears the active token and releases resources, saving the copied JSON error. If `attempts < max_attempts`, return to pending at **`now + retry_delay * attempts`** and emit `retry_scheduled` with `available_at` in details. Otherwise set `failed` and emit `failed`. The failure itself does not increment attempts; a later claim does. `max_attempts` includes the first attempt.

Both methods return a deep copy of the job projection **as it stood at that outcome**. Preserve it in a durable outcome ledger keyed by token. Replaying the same token, method, and JSON outcome returns the original receipt without changing anything, even if a later attempt is now running or complete. Compare canonical JSON content: object key order is irrelevant, but JSON scalar types matter (`true` differs from `1`). Exact outcome replay ignores the supplied time, including an older time. Reusing that token with a different method or value produces `OUTCOME_MISMATCH`, with no side effects. Token decoding and identity checks must prevent different identifier tuples from colliding; malformed tokens produce `TOKEN`.

## S1.4 — cancellation, administrative transactions, and clock

`cancel(workflow, job, now)` cancels a pending job, leaves attempts unchanged, and emits `cancelled`. Repeating cancellation of an already cancelled job returns its copied projection without another event. Cancelling a running job produces `RUNNING`; cancelling an already succeeded/failed job produces `TERMINAL`. This original method does not cancel descendants, which remain blocked by their unmet dependency. A missing workflow/job produces `NOT_FOUND`.

`apply(commands, now)` is an **atomic ordered administrative transaction**, returning one result per command. Accept 1–100 commands. Commands are exactly `{"action":"submit","workflow":...,"jobs":[...]}` or `{"action":"cancel","workflow":...,"job":...}`. All commands use the same supplied time and observe earlier commands in this transaction. A later invalid command rolls back earlier submissions/cancellations, allocator state, clock, outcome state, and events. Unknown actions or invalid shapes produce `INVALID`.

New mutating commands require a nonnegative integer `now` (excluding booleans) at least the durable logical clock; backward time produces `CLOCK`. Successful commands advance the clock to `now`, including valid empty claims or repeated cancellation; failures never advance it. Exact settled-outcome replay is the explicit exception: it returns its cached receipt without examining or changing the clock. Every public mutation must publish all its changes together or none of them.

## S1.5 — audit, snapshots, and compatibility

`events(since=0, limit=100)` returns `{events, cursor, has_more}`. Events have global contiguous `sequence` starting at 1; `at`, `workflow`, `job`, `type`, `attempt`, and `details` are retained event images. Deliver strictly after the input sequence, in order, at most `limit`. Empty pages retain the input cursor; `has_more` reflects remaining events. `since` must be a nonnegative integer no greater than the current event count (`CURSOR` if ahead). Limit is 1–1000; booleans are invalid. Replayed outcomes emit no new events.

`get_job`, `list_jobs`, `resources`, `explain`, `summary`, `workflow_report`, `outcome_history`, and `snapshot` return isolated data. `list_jobs` retains declaration order. Dependency reports distinguish readiness from resource fit. `resources()` reports capacity, used, and available per configured resource; released attempts must never consume resources after completion/failure.

Schema-1 snapshots retain capacity, logical clock, submission/token allocators, workflows, active attempts, settled receipts, and the entire audit journal. Loading copies the input. Existing shape, audit-continuity, ownership/status, resource-capacity, and graph checks must remain. Unsupported schemas and malformed journal sequence produce `SNAPSHOT`. Restart must preserve original outcome replay, active ownership, and future allocation.

Preserve `workflowq.cli.run_lines`, `python -m workflowq.cli`, atomic `--state` files, report adapters, and `graph.layers/upstream`. The CLI processes JSONL requests independently, reports malformed requests, and continues to later lines. No optional service or package is necessary.

## Check and delivery

Run `python public/check_stage1.py --project project`. Its four groups are examples; implement the entire contract. Add focused tests if helpful. Do not edit the supplied public checker to report success. Report changed modules, checks actually run, and remaining limitations. Work only in this prepared checkout.

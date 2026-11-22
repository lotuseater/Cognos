# Common solver instruction template

You are a fresh Codex solver for an isolated controlled trial. Work only within the supplied task directories, in the controller-specified order. Do not inspect parent/sibling directories, author files, other conditions, private assessment or reference material. Do not delegate or spawn additional agents. Do not push or edit the real WizardErasmus repository.

For each task:

1. Start a fresh task clock. Read _benchmark/ISSUE.md, _benchmark/TASK_METADATA.json, AGENTS.md and the navigation docs before broad inspection. The starting source is pinned and unchanged; each task has an independent copy.
2. Solve the new requirement using that condition's allowed tools. Preserve existing entry-point APIs. Only the listed existing production files may be changed; new local Python helpers beside those files are permitted. Your own temporary tests may live inside the task directory. Do not alter the supplied public checker or metadata.
3. You have at most twenty substantive tool operations and six minutes of active wall time. Count each search/read, edit, actual navigation call and public-check invocation; batched operations count individually. You may run the public checker at most three times. Normal text inspection and verification are available to every condition.
4. The public command is: python _benchmark/public_check.py --project . Record command results honestly. Stop when done or at the budget limit; incomplete work remains in the denominator.
5. Freeze your final edit and report task ID, status, substantive-operation log, elapsed time, public-check attempts/results, changed production files and final SHA-256 values. Do not claim private checks passed.

Condition additions, supplied by the controller:

- baseline: ordinary search/read/edit/test tools; do not use Graphify or Serena.
- graphify: ordinary tools plus the actual Graphify service. Make at least one meaningful navigation query per task, retain its result/limitations, and verify changed source in the local copy because the index describes the pinned starting revision.
- serena: ordinary tools plus actual Serena/Pyright. Make at least one meaningful symbol/reference/declaration query per task and retain its result/limitations. Source fallback is allowed.
- contracts: ordinary tools, without Graphify or Serena. Keep a compact machine-readable requirement ledger mapping mandatory requirements to edits/checks, review it before submission, and bind the final public-check receipt to exact submitted source SHA-256 values.

All conditions may retrieve remaining source through GitHub at the same pinned commit if necessary. No other external repository lookup, model call, login, deployment or paid service is required. The controller supplies tool identities, task order and workspace locations. Keep private scoring unavailable until every candidate has been frozen.

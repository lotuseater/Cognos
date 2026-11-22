# Multistep navigation task fixtures

These are two new feature requests against the exact WizardErasmus source commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`, prepared after the earlier six-task all-pass ceiling. They use unchanged pinned input source and do not reuse the separately discovered traceback follow-up defect. The fixture author is excluded from all solver trials.

| Task | Required interactions | Frozen groups | Public groups |
|---|---|---:|---:|
| `graph_snapshot_query` | Two persisted link formats, weight precedence, three traversal directions, shortest-depth discovery, global tie ordering, budget/depth truncation, induced edges, API compatibility, schema and dispatch, preservation | 20 | 4 |
| `working_memory_batch` | Ordered operations, exact historical key identity, stable IDs, hydration, one final capacity decision, one transaction, failure rollback, cache timing, scalar compatibility, read-tool reporting | 22 | 4 |

Each reference changes three existing modules: the subsystem persistence implementation, the database façade, and the MCP registration/handler layer. The exact changed paths and reference bytes are controller-only in each `private/` directory. Public scope permits the complete available production `src/mcp/` Python subtree and does not hand solvers an edit-target list. An alternative implementation is graded by behavior, not whether it matches the reference's organization.

## Provenance and public delivery

The source closure is the 40 exact Git blobs in `tests/fixtures/codex_agent_tasks/source_manifest.json`, obtained through the authorized GitHub connector at the pinned revision and verified by Git blob hash, SHA-256, and byte count. No upstream source modules are vendored here. Original source and full reference worktrees remain in scratch. `private/original_manifest.json` identifies the original blobs corresponding to the reference's edited files; there is no precondition patch or unreported seeded bug.

Each task has three public assets: `ISSUE.md`, `CONTRACT.md`, and a completely self-contained `public_check.py`. Copy the issue as `TASK.md` and `_benchmark/ISSUE.md`, the contract as `_benchmark/CONTRACT.md`, and the checker as `_benchmark/public_check.py`. Do not copy `private/`, manifests containing private paths, or this controller README into solver roots. The checker imports only the submitted project and the Python standard library.

The initial source matches the connected Graphify index revision; this is not a claim that index results remain current after an edit. Solver working-copy source is authoritative after changes. The existing partial source closure remains disclosed, and all arms may retrieve additional exact-revision source under the controller's common policy.

The intended next experiment uses ordinary Codex, actual Graphify, actual Serena, and the explicit evidence workflow, two fresh replicates per task/arm, a 40-operation/600-second ceiling, and at most four public-check runs. Those are controller policies, not claims of measured solve time. No model solver pilot or inference run was used to prepare or tune these fixtures.

## What validation executes

Both checkers load the actual submitted modules and invoke actual registered tool handlers. There is no extracted AST substitute or reference implementation in the grading path. Tests create isolated SQLite databases and use native SQLite. Optional vector extensions are disabled because these features do not use embeddings. The external cache invalidation callback is observed with a deterministic test callback, allowing exact call counts and committed-state observation without a production cache. No production data, desktop service, model download, or compiler is involved.

The private checker includes the four public groups and adds sixteen/eighteen requirement groups. Counts are method-level groups; looped assertions are not independent trials. Every private group maps to an explicit public-contract section in `manifest.json`. Reports use one JSON stdout object with `fully_passing`, `groups_passed`, `groups_total`, and named `groups`; normal unittest diagnostics go to stderr. A nonzero exit indicates incomplete behavior.

Reproduce original, reference, and six semantic mutants per task with:

```bash
python tests/fixtures/codex_multistep/navigation/validate_fixtures.py \
  --source /absolute/path/to/pinned/source \
  --work-root /absolute/path/to/new/scratch/directory
```

The validator refuses an existing work root, verifies the entire starting source closure, applies the compact reference patches to new copies, runs public and complete checks, materializes semantic mutant patches, and records exact source/checker hashes plus group outcomes in each task's `private/validation.json`. It never changes the supplied source. Frozen source/protocol manifests and scored solver receipts belong to the parent experiment harness.

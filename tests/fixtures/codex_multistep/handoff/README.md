# Staged coding fixtures with an actual implementation handoff

These two controller fixtures support a comparison of ordinary generic handoff notes with a structured evidence/memory/contract workflow. They do not contain authored handoff notes. The harness must create notes from actual completed stage-1 draft/history and resume the same frozen draft in fresh stage-2 agents. Both conditions receive identical original requirements, source, public evidence, and new issue; only the workflow instructions and resulting real note differ.

## Cases and author checks

| Case | Initial Python modules / lines | Original stage-1 pass groups | Stage-1 reference | Final reference | Semantic mutants rejected |
|---|---:|---:|---:|---:|---:|
| `field_sync` | 12 / 710 | 5 / 12 | 12 / 12 | 24 / 24 | 4 / 4 |
| `lease_workflows` | 12 / 701 | 5 / 12 | 12 / 12 | 24 / 24 | 4 / 4 |

`field_sync` starts with atomic ordered offline commits, graph constraints, optimistic versions, independent tenant/client identities, portable schema-1 state, a local outbox, and CSV/JSONL reporting. Its late issue adds whole-batch compaction, durable expired replay identities, bootstrap/reset behavior, and atomic queue acknowledgement with scoped temporary-reference rewrites and alias shadowing.

`lease_workflows` starts with a resource-aware DAG runner, stable priority/declaration order, attempt-dependent retry timing, immutable outcome receipts, logical time, and multi-command administrative transactions. Its late issue adds explicit lease expiry/reconciliation, owner-checked monotone renewal, stale-token fencing, transitive cancellation, and safe schema-1 migration for already-running unleased workers.

The final suite has 24 named groups per task: the exact 12 earlier-contract groups plus 12 new/interaction groups. Public examples expose four groups at each stage. Group-level pass counts measure partial quality; full success means all applicable groups pass. Groups map to explicit clauses in the public issues through the per-case manifest. Checkers use behavioral observations and public snapshot/API fields; they never require a reference implementation's file layout beyond the existing import package.

## Isolation and materialization

Each case has an explicit `manifest.json`:

- Copy `project/` as the initial source tree, and only files listed in `stage1_public_files` as stage-1 support. Keep the relative `public/` structure.
- Do not expose the task manifest, `private/`, `authoring/`, future-stage issue/checker/history, or this controller README to the solver.
- Freeze the actual resulting stage-1 implementation before producing notes or exposing stage 2. Never replace a failed/partial draft with a reference or repair it between conditions.
- For stage 2, attach only `stage2_public_files`, retain the original issue/history/public checker, and resume each branch from that exact stage-1 artifact. Each branch receives its actual generated note.
- Real generic/structured note creation, note length and tool budgets, repeated trials, phase isolation, event capture, and correctly charged shared-stage accounting are owned by the parent harness.

Historical materials are intentionally small and naturally scoped. They contain actual starter-API request/response captures, a schema-1 local queue/export, and dated derived triage/design hypotheses explicitly superseded by approved issues. The raw and derived materials are identical in both conditions. They test source selection without hiding requirements or providing a treatment oracle.

## Checker interface

Public commands in a prepared task root are:

```sh
python public/check_stage1.py --project .
python public/check_stage2.py --project .
```

The `--project` argument accepts either a directory directly containing `syncdesk/` or `workflowq/`, or a parent containing that package under `project/`. Each public checker is standalone and contains no import from controller-only helpers. Stage 2 should run both public checkers.

Controller grading accepts absolute project paths and can run from any working directory:

```sh
python CASE/private/checks.py --project FROZEN_PROJECT --stage 1
python CASE/private/checks.py --project FROZEN_PROJECT --stage 2
```

The checker emits one JSON object with `fully_passing`, `groups_passed`, `groups_total`, and `groups` (each entry contains `name`, `passed`, and optional `error`). It exits 0 only when every applicable group passes, otherwise 1. Stage 1 has `g01`–`g12`; stage 2 has `g01`–`g24`. A collector should use the manifest's full group list as its denominator if a candidate cannot import.

## Reproducing fixture-author validation

These commands regenerate controller references and public original sources, then generate public examples/evidence, run original/reference checkers, and reject semantic mutants. Do not run them inside a trial checkout.

```sh
python tests/fixtures/codex_multistep/handoff/authoring/build_field_sync.py
python tests/fixtures/codex_multistep/handoff/authoring/build_lease_workflows.py
python tests/fixtures/codex_multistep/handoff/authoring/finalize.py
```

The finalizer records all group results in each `private/validation.json`, writes explicit public allowlists and SHA-256 hashes, and cleans Python bytecode directories. It invokes no model, performs no solver pilot, and produces no handoff note. References are controller-only and are not used to create any trial implementation or treatment note.

The cases are synthetic local Python systems. Their difficulty is not a measured solver outcome at authoring time. They exercise sequential state, compatibility, error rollback, and maintenance across a late requirement; they do not claim to measure production concurrency, remote infrastructure, or arbitrary repository-scale work. Both cases are author-validated and await independent parent review before study freeze.

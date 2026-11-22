# Broader Codex workflow fixture authoring contract

This is a separate, not-yet-frozen study requested after the six-task Wizard
navigation study began. There are eight mechanisms, three new scenarios per
mechanism, and two paired final solver policies per scenario. Authors and fixture
reviewers may not act as solvers. Do not use another solver's answers to design
checks. Each hidden check must map to an explicit public requirement.

## Ownership and layout

Each case is self-contained at `cases/CASE_ID/`:

- `project/`: starting source only, two or more production files where sensible;
- `issue.md`: complete public requirement, explicit interfaces and allowed edits;
- `public_check.py`: portable standalone checker, `--project PATH --result PATH`;
- `private_check.py`: controller-only full checker with the same interface;
- `reference.patch` or `reference/`: controller-only passing implementation;
- `assets/`: optional public histories, candidate artifacts or raw logs;
- `case.json`: identity, mechanism, language, allowed files, check counts,
  source provenance, requirements/check mapping, special setup and limitations;
- `validation.json`: original/reference check outcomes and semantic-mutant checks.

The checker JSON has `groups_passed`, `groups_total`, `fully_passing` and `groups`
(each with `name`, `passed`, and failure `detail`). Public checks report only
their public groups. Full checks include those groups plus hidden groups. Use
three public and at least seven hidden groups per case unless a clear reason is
recorded. Group counts represent requirement groups, not individual assertions.

Private materials never enter solver copies. `project/`, `issue.md`, public
checker and `assets/` are copied explicitly. The source can be newly authored
repository-style code inspired by verified source mechanisms; describe it as
such, not as an executed upstream application or an upstream reported bug.
Prefer multi-file integration and stateful behavior over another set of isolated
algorithm functions. Python, C++ (g++14), and JavaScript (Node24) are available.
No PHP is installed. No new package, network service or model is required.

## Eight mechanism families

1. `cognos_hypothesis`: structured competing hypotheses and evidence before repair.
2. `cognos_independent_review`: shared real Codex initial draft, author self-review
   versus an independent fresh Codex reviewer/repairer with the same extra budget.
3. `probabilistic_selection`: incumbent-preserving selection after executable
   checks; invalid evidence and ties do not justify replacing a candidate.
4. `probabilistic_provenance`: bind evidence to exact source/task identities and
   treat duplicated/derived reports as dependent rather than extra votes.
5. `wizard_diagnostics`: bounded, source-linked failure summaries with full raw
   logs available as fallback.
6. `wizard_recovery`: validate and recover a task artifact after interrupted work,
   including corrupted, stale and incomplete checkpoints.
7. `codex_task_memory`: generic short handoff summary versus explicit compact
   task-memory record; both are produced by Codex from the same task history.
8. `slava_contracts`: executable contract and differential/metamorphic checks
   spanning multiple components or backends.

Paired policies receive identical task contracts, starting sources, public
examples and underlying raw evidence. Ordinary Codex has full normal search,
editing and test access. Treatment-only helpers may organize or validate that
same evidence, but must not contain hidden checks, reference answers or oracle
labels. A model may still solve a control through good ordinary engineering.
Do not make controls intentionally incompetent.

## Special-case rules

For selection/provenance/recovery, public candidate artifacts may be partial
solutions, but the final task must require real implementation work as well as
choosing or validating a file. Recorded passing/failing check receipts must be
generated from actual executions on the identified candidate bytes; fixtures may
intentionally make the receipt stale or duplicate it, clearly described as a
controlled workflow stressor. Never fabricate an execution result.

For memory, supply a realistic, explicitly simulated multi-message task history
and a latest continuation request. Keep the full history available to both
solver policies. A separate Codex note producer gets the same history and the
same 1,200-character allowance under either generic-summary or structured-memory
instructions. The subsequent coding solver is a fresh context. Author-written
oracle summaries are not model-produced memory.

For independent review, do not author a public correct draft. A fresh Codex author
will make an initial candidate; the controller forks those exact bytes to the
author-review and independent-review branches before either revision. Private
grading follows both frozen revisions. All initial and revision work is charged.

## Pre-inference gates

Validate every reference against every public and full check. Ensure unchanged
source fails at least one mandatory group, and at least one plausible incorrect
solution is rejected for each case. Independently review requirements, source,
public checks, full checks and reference validation; the reviewer must not repair
solver submissions. Freeze all case inputs and policy instructions before any
solver trial in this broader study. Preserve all scheduled failures and timing
overruns. No improvement claim follows from reference validation alone.

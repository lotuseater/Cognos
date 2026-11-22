# Protocol: do navigation and evidence mechanisms help Codex solve coding tasks?

Prepared 2026-11-22, before any solver-agent trial on this task fixture. This is
a separate experiment from the local Qwen studies. The user's question concerns
Codex itself as the solver, not a Codex reviewer interpreting Qwen's outputs.

## Question and unit of comparison

Compare fresh Codex solver contexts on the same six real-source changes in the
Graphify-indexed WizardErasmus repository. Each condition receives the same
starting source, task requirements, public checks, permitted edits and budget.
Private assessment stays outside every solver workspace and is applied after
the submitted patches have been frozen.

The tasks are new requirements against the existing indexed code, not reverted
fixes or injected bugs whose solutions Graphify could retrieve from the index.
Starting source is pinned to WizardErasmus
`4f2b4faeaa085115d14df3af8c99ef6cd44ad957`. The source closure is a partial checkout;
all conditions may retrieve further source at that exact revision through the
connected GitHub tools. No condition has privileged access to reference patches
or final assessment. Other repositories and production branches are unchanged.

Stable task identifiers:

1. `traceback_terminal_messages`
2. `syntax_multiedit_paths`
3. `prefetch_canonical_budget`
4. `digest_severity_budget`
5. `test_selection_identity`
6. `scoped_hook_dedup`

The fixture manifest is authoritative for exact requirements, source paths,
public checks, private checks and allowed-file boundaries. Source and fixture
hashes are frozen before solver launch. Repository instructions are included in
the source snapshot; the experimental constraints and explicit user task govern
the isolated trial. No full Windows application or desktop workflow is assumed.

## Four conditions

| Condition | Available mechanism | Required behavior |
|---|---|---|
| Ordinary Codex | Text search, source reads, edits, public tests and normal reasoning | Solve normally without Graphify or Serena; verification is allowed |
| Codex + Graphify | The same tools plus the actual connected Graphify service | Use at least one meaningful Graphify navigation query per task; verify partial or stale results against source |
| Codex + Serena | The same ordinary tools plus actual local Serena/Pyright | Use at least one meaningful symbol/reference/declaration query per task; record tool results and use ordinary source fallback when needed |
| Codex + explicit contract/receipt policy | Ordinary tools plus a prescribed compact task ledger and result receipt | Map mandatory requirements to edits/checks, then bind the final candidate hashes to the executed public-check result |

The baseline already permits tests and inspection. It is not an artificially
unverified agent. The fourth condition tests additional explicit process rather
than claiming that basic verification is unique to the imported repositories.
It combines a small task ledger, a final contract review and artifact identity;
this pilot cannot attribute an effect separately to those components.

The Graphify condition uses its actual indexed source and relationships. It is
not the local AST surrogate used in the small-Qwen pilot. Serena uses the real
installed fork and language server. A navigation error or incomplete response
is retained, and normal source inspection remains available. A fixed source
snapshot is not proof that a graph remains current after the solver edits a file;
changed source must be read from the working copy.

## Solver isolation and budget

Each condition is a newly spawned Codex context with no prior task solutions or
grading results. All use the same inherited model/configuration; no model
override is applied. Each task starts from its own clean source copy, so one
task's fix cannot satisfy or interfere with another task. No additional solver
subagents are permitted inside a condition.

A condition processes its six tasks in one context. Rotating task order reduces
but does not eliminate learning about the repository across tasks. The allowed
source files are named in the public task manifest, so this experiment mainly
tests symbol-level navigation, implementation and verification after coarse
file localization; it does not measure discovery of an unknown subsystem.
Solver separation is by fresh context and explicit workspace restrictions on a
shared host, not an operating-system security boundary. Tool traces are retained
to check compliance. There is one trial per condition/task and no controlled
Codex sampling seed, so run-to-run variance remains unmeasured.

The common ceiling is 20 substantive tool operations and six minutes of active
wall time per task. A substantive operation is a source search/read, edit,
navigation-tool call or public-check invocation; batched operations are recorded
individually in the solver worklog. Up to three public-check runs per task are
allowed. Clock checks and writing the final administrative receipt are not coding
operations. The ceiling is a stopping rule, not a requirement to spend the full
budget. Solver reports retain the operation log; model-internal token usage is
not available and is not claimed to be matched.

All conditions may create their own temporary diagnostics or tests in their task
workspace, but must not alter the controlling public checks or inspect private
assessment/reference files. Only the task's allowed source files are submitted.
Source integrity and allowed-file checks precede private grading. Task order is
rotated between conditions to reduce a fixed ordering advantage; no model
receives another condition's responses.

The contract/receipt condition keeps a short machine-readable record containing
task id, mandatory requirements, intended files, checks and final source hashes.
Its final public check must refer to the exact submitted source bytes. This
tests an auditable workflow; a correct receipt does not certify semantic
correctness beyond those checks.

## Outcomes

The primary outcome is complete-task success: the submitted allowed patch must
pass every frozen private requirement group and the public checks. Unfinished
tasks, invalid patches, unavailable tooling and exceeded budgets stay in the
scheduled denominator. Partial assertions are diagnostic, not independent
trials or a substitute for whole-task success.

Secondary observations include public-check failures/repairs, source locations
used, navigation misses/fallbacks, observed action counts, elapsed wall time,
changed files, and whether final check receipts match the submitted bytes. Any
process advantage must be reported separately from accuracy. Timing on a shared
host is indicative; conditions may run concurrently, and no equal-compute or
exact-token claim is made.

This is a small paired engineering pilot. Six tasks cannot establish broad
Codex performance, general superiority of a navigation service, or a reliable
effect size. If every condition solves the tasks, report the ceiling rather than
manufacturing an accuracy advantage from fewer bytes or different tool calls.
If a mechanism helps only one case, identify the case and the actual evidence.

## Separate larger-Qwen work

An official Qwen2.5-Coder-7B-Instruct Q4_K_M checkpoint has been downloaded and
verified against pinned Hub metadata. A single bounded smoke succeeded at a
measured peak child RSS of about 7.05 GiB on this CPU host. That smoke is not a
scored coding result. The larger-Qwen comparison uses sixteen new function
tasks with the same frozen task/prompt versions for 1.5B and 7B. A separate
sixteen-task miniature-repository fixture has also been prepared; measurement
on that fixture is not implied. Following the user's clarification, the actual
repository-navigation comparison is prioritized on Codex agents. Codex-agent
outcomes are not an equal-token leaderboard against the host-controlled
local-model calls.

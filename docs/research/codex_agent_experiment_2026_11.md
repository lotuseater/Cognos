# Codex repository-workflow pilot — November 2026

## Result

All four workflows solved all six scheduled WizardErasmus tasks: **6/6 complete
tasks and 72/72 public-plus-hidden requirement groups per workflow**. Ordinary
Codex, Codex with actual Graphify navigation, Codex with actual Serena navigation,
and Codex with an explicit contract/receipt policy therefore reached the same
accuracy ceiling. This pilot establishes that each workflow completed these
bounded changes. It supplies no observed accuracy gain from adding any of the
three mechanisms, and it does not establish general equivalence between them.

The independent audit reconciled all 24 frozen candidates with their source
hashes, operation receipts and saved private results. All **418 audit checks**
passed. This was a read-only audit of the recorded experiment: no candidate was
executed again, no score was replaced, and no model call was made for the audit.
The controlling records are `cognos-codex-agent-assessment/summary.json`, the
24 per-task `assessment.json` and `result.json` files, and the independently
derived `independent_audit.json` in that directory.

## What was compared

The [predeclared protocol](codex_agent_protocol_2026_11.md) assigned one fresh
solver context to each workflow, using the same inherited host model and
configuration with no model override. Each context processed six tasks, in a
rotated order. Each task had its own clean source copy. Solver subagents and
cross-condition solution inspection were prohibited. Execution used the host's
fresh-agent interface; internal reasoning tokens and exact model usage were not
exposed by that interface.

The source was a 40-file partial checkout of
[WizardErasmus at `4f2b4fae`](https://github.com/lotuseater/WizardErasmus/tree/4f2b4faeaa085115d14df3af8c99ef6cd44ad957).
All initial source bytes matched the pinned Git blobs. The tasks were newly
specified requirements against that starting code, so the index contained the
starting implementation rather than a reference solution to the new task.
Further source retrieval at the same revision was permitted. The task's allowed
production files were named in advance, substantially reducing coarse file
localization difficulty.

The baseline could inspect source, search, edit, run the public checks, and write
its own diagnostics. The Graphify and Serena conditions added actual navigation
tools to that baseline. The contract condition added a small requirement ledger,
explicit final contract review, and source hashes bound to a public-check
receipt. Its combined treatment cannot identify the individual contribution of
planning, review, or artifact identity.

The common task ceiling was 20 substantive operations, six minutes of active
wall time, and three controlling public-check invocations. A substantive
operation was a source read/search, edit, navigation call, or check; the receipts
counted batched source operations separately. This is an action budget, not an
equal-token or equal-compute constraint. Two interrupted tasks require the timing
qualifications below.

## Accuracy and verification

| Workflow | Complete tasks | Requirement groups | Source integrity | Recorded operations | Public-check invocations |
|---|---:|---:|---:|---:|---:|
| Ordinary Codex | 6/6 | 72/72 | 6/6 | 55 | 6 |
| Codex + Graphify | 6/6 | 72/72 | 6/6 | 55 | 6 |
| Codex + Serena | 6/6 | 72/72 | 6/6 | 57 | 7 |
| Codex + contract/receipt policy | 6/6 | 72/72 | 6/6 | 57 | 6 |

Each task had two public and ten hidden `unittest` methods, for twelve scored
groups. A method could contain several assertions or subtests; these did not
increase the denominator. Complete success required every group to pass and
the candidate to meet the permitted-source boundary. The 288 recorded passes
across workflows are repeated assessments of six tasks, not 288 independent
coding problems. No scheduled candidate was dropped.

| Task | Main new requirement | Outcome in every workflow |
|---|---|---:|
| `traceback_terminal_messages` | Attach each traceback block's terminal exception to its frames; preserve complete diagnostic identities | 12/12 |
| `syntax_multiedit_paths` | Validate every distinct canonical edited file using the event working directory | 12/12 |
| `prefetch_canonical_budget` | Deduplicate canonical paths and spend snippet slots only on readable, nonempty results | 12/12 |
| `digest_severity_budget` | Prioritize displayed signals by severity while preserving raw counts and streaming behavior | 12/12 |
| `test_selection_identity` | Merge normalized path identities, self-tests, coverage and trigger provenance consistently | 12/12 |
| `scoped_hook_dedup` | Isolate suppression by literal hook/scope pairs; preserve reset, TTL and bounded-state behavior | 12/12 |

The [fixture manifest](../../tests/fixtures/codex_agent_tasks/public_manifest.json)
and [freeze manifest](../../tests/fixtures/codex_agent_tasks/freeze_manifest.json)
define the requirements and identities. The author preflight recorded 72/72
groups for references and 27/72 for the unchanged source, with zero complete
unchanged-source passes. Independent preflight reviewed all 72 requirement
methods without inspecting the reference patches. Two specification/harness
clarifications were applied before freeze: explicit normalized test-file output
spelling and installing the optional syntax-persistence mock before module
import. No check was changed in response to solver results.

### Source and receipt integrity

The controller froze all candidates before private grading. The independent
audit verified the fixture's public/private file hashes, all 40 starting source
blobs in each task's initial commit, final source hashes, archived patch and
receipt hashes, protected task/check files, and the allowed-source boundary.
The saved per-method pass flags reconcile with all per-task results and the
summary. The collector also records that source hashes did not change during
grading. The audit adds no new semantic assessment beyond those recorded checks.

Serena serialized its generated `.serena/project.yml` in all six task copies.
The collector treated this as tool metadata after confirming that project name,
Python language, UTF-8 encoding, and `read_only: true` remained intact. The audit
verified the recorded configuration hash and those core settings. This was not
a production-source modification.

All six contract ledgers contain requirement mappings and final source hashes
matching the frozen submissions. Their final public-check files match the
receipt hashes and record passing outcomes. These artifacts support final
source/check identity. The final ledger alone is not independent timestamp
attestation of exactly when every planning entry was first written, and a
correctly bound receipt certifies only the checks it records.

## Actual navigation evidence

### Graphify

The Graphify condition made **six actual connected-service calls**, one per
task: three `gx_node` calls and three `query_graph` calls. All six saved responses
reported the expected source commit and the same indexed build
`c01c1699-e32c-4d22-b3f1-bf248c820aaf`. Their transport outcomes were fulfilled.
The full requests and responses are retained in each task's
`_benchmark/work/receipt.json`, with a short explanation of how the result was
used. This phase used the service, rather than the AST relationship surrogate
used in a separate local-model pilot.

Examples of source-grounded use include locating canonicalization at
`_parse_match_paths`, the `summarize_log`/`_signal_flags` integration, and the
suppression module's `should_emit`, reset and pruning paths. The source index was
checked at the starting revision; edited working-copy code still required
ordinary source inspection.

There was a meaningful completeness limit: the `gx_node` result for
`select_tests` provided the multiline signature without the implementation
body. The solver retained that result and read the local source for the missing
body. Natural-language retrieval also returned some broader context, including
an unrelated parser in the traceback query. Six successful calls are not a
measurement of graph recall, precision, complete dependency coverage, or whether
each retrieved token helped the solution.

### Serena

The Serena condition made **six actual `find_symbol` calls**, one per task,
through local Serena 1.2.0/Pyright using the installed fork at
[`ab98ea67`](https://github.com/lotuseater/serena/tree/ab98ea676253e7a4efee7bc9f9aa7caf51cc6c52).
Each per-task `serena_result_1.json` identifies the actual Python API/LSP backend
and contains the request, raw response, parsed symbol and timing. All calls
reported success. The independent audit compared every returned definition body
with its exact line range in the pinned starting source: **6/6 matched**.

The queried symbols included `_parse_match_paths`, `summarize_log`,
`select_tests`, `should_emit`, the syntax hook's `main`, and
`_parse_errors_from_output` inside the approximately 414 KB MCP server module.
These receipts demonstrate real language-server symbol retrieval on the task
copies. They do not establish reference-search coverage or a general advantage
over the ordinary source reads that remained available.

### Failures and recovery retained in the record

The Graphify syntax task attempted an upstream pytest invocation in an
interpreter without pytest; the controlling standalone checker and focused
standard-library diagnostics still ran. Its selection task used the source
fallback described above. During the interrupted traceback task, an
administrative log write exceeded the shell argument limit, and the execution
store was reset. Persisted logs and the tool transcript recovered the evidence;
one completed source-read entry was reconstructed and identified as such.

In the Serena digest task, a quoted temporary edit helper failed, so the first
public check ran against unchanged code and failed 0/2. After correcting that
helper, the second public check passed 2/2. The failed attempt remains counted.
A mistaken working directory rejected one selection-task metadata read before
process creation; the corrected read is also recorded. Ordinary `diff` exit
status 1 indicated source differences and was not classified as a tool failure.
The contract condition recovered one administrative serialization error without
changing production bytes. None of these events was removed from the scheduled
task denominator.

## Action and time accounting

The audit independently counted the operation lists: **55, 55, 57 and 57**.
Every list matches its receipt count and stays within 20 operations per task.
All controlling public-check counts stay within three per task. These modest
differences do not establish efficiency gains: operations vary in size, ordinary
reads remain available in every condition, and the interface does not disclose
internal token use.

| Workflow | Sum of raw task seconds | Sum using recorded active-time qualification |
|---|---:|---:|
| Ordinary Codex | 406.634 | 406.634 |
| Codex + Graphify | 1,903.756 | 602.790 |
| Codex + Serena | 1,941.773 | 542.832 |
| Codex + contract/receipt policy | 438.527 | 438.527 |

These are sums of task intervals, not the experiment's end-to-end wall time.
Conditions could overlap on the shared host. They should not be used as a
latency ranking.

The Graphify traceback task records 1,567.805 raw seconds. Its qualified value,
266.839 seconds, charges a conservative 160 seconds for pre-resume work plus all
elapsed time after the observed resume. The exact suspension boundary is
unknown. The Serena selection task records 1,475.640 raw seconds and 76.698
qualified seconds after excluding an observed 1,398.942-second operation gap.
That gap includes any unlogged reasoning or administration as well as the
interruption. The parent controller authorized the exception, but neither
quantity is an exact measurement of active model compute. All qualified task
values fall below the six-minute ceiling; strict uninterrupted timing compliance
cannot be reconstructed for these two cases.

## Evidence inventory and interpretation limits

The preserved experiment directories are siblings of the Cognos checkout:

- `cognos-codex-agent-source/WizardErasmus`: immutable pinned partial source and
  manifest provenance.
- `cognos-codex-agent-trials`: 24 isolated copies, solver final reports, public
  checks, ordinary tool worklogs, Graphify responses, Serena results and ledgers.
- `cognos-codex-agent-assessment`: all-candidate freeze record, 24 source patches,
  source/receipt hashes, private results, aggregate summary and independent
  audit. The freeze manifest SHA-256 is
  `a7f9ae1f05aabdc5c2785ceff30085d474081e599d809042fca6049ede447d73`.
- [Collector implementation](../../tools/collect_codex_agent_trials.py): the
  source-boundary, freeze-before-grade and final integrity procedure.

This study covers six explicit Python changes with known allowed files and
focused checks. It does not assess unknown-subsystem discovery, repository-wide
regression risk, deployment, a full Windows/C++ application build, or long-term
maintenance. One trajectory per workflow leaves model variance unmeasured;
processing several tasks in each context also allows repository learning despite
rotated order. Isolation used fresh contexts and workspace rules on a shared
host, not a security boundary that makes private-file access impossible.

The useful result is the combination of complete task success and inspectable
mechanism evidence: actual Graphify and Serena navigation worked, source
fallbacks were available, and source-bound receipts were auditable. Because the
baseline also solved every task, these data cannot identify an accuracy benefit.
The broader workflow study is a separate, predeclared follow-up; its preparation
or tool availability must not be described as a completed performance result.

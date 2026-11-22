# Instrumented Codex repetition: correctness, work, time and output volume

The user requested richer metrics and a repeat wherever earlier Codex or 7B
experiments lacked them. This report covers the fresh repetition of the six-task
WizardErasmus comparison. The matched Qwen repetitions and their actual runtime
token counts are in [the expanded model report](expanded_feedback_experiment_2026_11.md).
The separate 24-scenario workflow study has its own
[pre-inference protocol](codex_workflow_protocol_2026_11.md).

## Result

**Actual-token repetition remains pending.** This instrumented repetition captures
clocks and tool text but does not satisfy the user's requirement for actual Codex
input/output usage. See the [native-usage investigation](codex_native_usage_investigation_2026_11.md)
for the observed startup/storage blockers and the gate for a proper repeat.


**Every condition passed all six tasks and all 72 public/private requirement
groups.** All submitted patches respected production scope, retained protected
inputs, and had a successful final public check bound to the submitted source.
The frozen checks observed no correctness regressions; there were no task-budget
violations or timeouts. This repeats the original study's ceiling; it does not demonstrate an
accuracy benefit for Graphify, Serena or the requirement ledger.

| Fresh condition | Complete tasks | Requirement groups | Sum of task wall time | Median task time | Recorded substantive operations | Public-check invocations |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary Codex | 6/6 | 72/72 | 466.561 s | 73.158 s | 40 | 7 |
| Codex + actual Graphify | 6/6 | 72/72 | 476.473 s | 66.096 s | 41 | 7 |
| Codex + actual Serena/Pyright | 6/6 | 72/72 | 488.485 s | 74.091 s | 47 | 6 |
| Codex + requirements ledger | 6/6 | 72/72 | 488.645 s | 88.383 s | 47 | 6 |

Times include inference between recorded operations and task-specific tool work.
They exclude agent bootstrap and gaps between tasks. They are observed task spans
on a shared host, not isolated execution-speed estimates. These fresh repetitions
had no reported user/host suspension. The original study's interrupted spans are
preserved separately rather than merged into this table.

Graphify added 9.913 seconds to the six-task sum relative to this baseline;
Serena added 21.924 seconds and the ledger 22.084 seconds. With one condition
context, a rotated task order, a small custom suite and shared-host contention,
these are descriptive differences rather than stable performance effects. The
Graphify median being lower while its sum is higher is another reason to retain
per-task results instead of ranking methods from one aggregate.

## What the token columns measure

Native Codex input, output and reasoning-token usage are **unavailable** through
the exposed collaboration interface. An installed Codex CLI probe failed before
inference with `Read-only file system (os error 30)`; a second probe using its
documented writable log and SQLite locations also failed. No model usage was
obtained from those probes, and no credentials or access-control workarounds were
used. Native usage fields remain JSON `null`, not zero.

The repeat instead records observable task-tool requests and exact returned
text and counts them with pinned `tiktoken==0.12.0`, `o200k_base`. Request counts use
compact JSON serialization with `external_response` excluded; returned counts use
the exact recorder display. Request text is
the visible text sent by the solver to a coding tool; returned text is the tool
content presented back to the solver. The counts are useful for studying tool
verbosity. They **are not total model tokens, billing usage or complete context
processing**. Hidden reasoning, system/tool definitions, provider framing,
repeated processing of conversation history and unrecorded administrative text
are outside this measurement.

| Fresh condition | Observed tool-request text tokens | Observed returned-text tokens | Recorded nonzero-exit operations | Truncated returns |
|---|---:|---:|---:|---:|
| Ordinary Codex | 9,805 | 33,962 | 1 | 0 |
| Graphify | 9,507 | 41,807 | 0 | 1 |
| Serena | 11,217 | 41,324 | 2 | 0 |
| Requirements ledger | 9,084 | 37,602 | 1 | 0 |

Graphify returned about 23% more observed text and Serena about 22% more than this
baseline. That is an observation of these tool interactions, not a claim that the
methods increased total model input by those percentages. The requests, source
snippets, generated edits and chosen diagnostics differ across agents.

The frozen navigation-repeat protocol treats pure ledger-file writes as
administrative. Their elapsed time remains inside the task clock, but writes
outside the recorder are not included in the request-text column. Final ledger
artifacts are retained; a final artifact does not reconstruct every intermediate
write. Consequently the ledger's smaller observed request count must not be
interpreted as a measured reduction in generated model output. The broader
workflow protocol, frozen before those solvers began, records substantive ledger
and note writes as operations.

## Scope, quality and verification

The tasks required block-aware traceback messages, canonical multi-file syntax
validation, an emitted-snippet prefetch budget, severity-ranked diagnostics,
normalized test-selection identity, and literal hook/scope deduplication. They
used the same pinned WizardErasmus partial source closure and frozen public and
private checks as the original comparison. Task files were identified in the
request, so this tests symbol/source navigation rather than finding an unknown
subsystem in a large repository.

All four agents used capable ordinary coding tools and could write their own
edge-case checks. Graphify performed one actual connected navigation query per
task. Serena performed actual local Python/Pyright queries through the pinned
adapter. No AST-only substitute was labeled as either service. The ledger arm
recorded requirements and checked them against actual edits and verification.

| Quality or integrity measure | Result in every condition |
|---|---:|
| Complete required behavior | 6/6 tasks |
| Public and private requirement groups | 72/72 |
| Allowed production scope and immutable controlling input | 6/6 |
| Successful final public check matches submitted source hashes | 6/6 |
| Tasks within declared 20-operation / 360-second budget | 6/6 |
| Source unchanged after submission and private grading | 6/6 |

Patch sizes and changed files are saved per task in `metrics_summary.json`. They
describe edit breadth, not quality. For example, several conditions extracted a
small shared traceback parser while the Graphify implementation changed the two
existing parser entry points. Passing groups establish the tested requirements;
they do not establish application-wide reliability, performance, Windows runtime
behavior, or every possible malformed input.

### Retained failures and measurement limits

- Baseline's first traceback public-check attempt failed because the output
  directory did not yet exist. The directory was then created and the check
  passed. This is recorded setup/instrumentation overhead, not a production-code
  functional failure.
- One baseline recorder launch used a mistyped executable path. It failed before
  task source access; its delay remained in the task clock, and the final
  manifest discloses that the attempted request was outside the recorder log.
- Serena retained an unsuccessful search containing an absent path and a read
  command with a syntax error; the corrected operations succeeded.
- The ledger condition retained one unsuccessful search containing an absent
  alternate test path. Graphify's one bounded response retains both the displayed
  text and complete raw result.

Recorded nonzero exits are not automatically a code-quality error: an expected
failing diagnostic and an invalid shell request have different meanings. Raw
requests, returns, exit codes and final manifests allow those distinctions to be
examined. No failed attempt was erased from the experiment.

## Audit and reproduction

The fresh repetition was frozen at `2026-11-22T19:45:59.091088+00:00`. All four
`FINAL.json` submissions existed before private grading. The collector froze all
24 candidate patches and source hashes before running any private checker. A
read-only audit then recomputed serialized request/returned text counts, raw-byte
digests, journal chains, operation counts and check-to-source binding.
**All 2,972 recorder checks passed.** This is controller verification; independent
review of the original study remains a separate 418-check audit.

Key identities:

| Item | SHA-256 or commit |
|---|---|
| WizardErasmus source commit | `4f2b4faeaa085115d14df3af8c99ef6cd44ad957` |
| Frozen six-task fixture manifest | `a7f9ae1f05aabdc5c2785ceff30085d474081e599d809042fca6049ede447d73` |
| Instrumented-repeat protocol | `0a576b078bc74a51bcc941d071dbf859c8e7f4663ebffe3d90f28989825065d2` |
| Recorder | `c246a38111ad09309c4dffd1eb5ceced98362f333ed4f303dcde61768d8156f1` |
| o200k mergeable-rank table | `6b1b104fbdf5ea90370ff838e90173c0c01774c47a5ef98c470fb7375d65f386` |

The evidence package retains original and repeated assessments, public-check
outputs, failed operations, raw navigation output, source patches, frozen
protocols and final manifests. It omits model weights and full upstream source
clones. Reproduction needs the pinned upstream source, matching public fixture,
actual connected Graphify repository, the pinned Serena environment, and fresh
solver contexts. Native Codex token metadata is still unavailable; rerunning this
recorder does not create provider usage fields.

The result supports keeping external checks and concise source-backed retrieval
as tools that may help on particular tasks. It does not support enabling an
additional workflow by default on the claim that this suite proved an accuracy
or total-token-efficiency improvement. The broader experiment tests different
failure modes and is reported separately.

## Supplementary blind quality review

After freezing these results, condition-blinded review examined both hook-scope
deduplication and traceback parsing across all four arms. A focused post-hoc
traceback example contains `File "settings.cfg", line 7` only in terminal exception
text, with no actual frame. The Graphify, Serena and ledger candidates fabricated
a location in both parser entry points; the ordinary candidate returned no frame.
The new diagnostic was independently reproduced and candidate hashes were verified.
The original 72/72-per-arm primary scores are preserved: this is additional
evidence of an untested contract defect, not a retrospective benchmark change
or evidence that the retrieval tools caused the defect. The [quality review](codex_quality_review_2026_11.md)
records the exact case, mapping, sample and limitations.

A later independent audit covers this repeat and all 57 broader workflow stages:
14,312 artifact/arithmetic assertions pass with zero discrepancies. It confirms
six actual Graphify queries and eleven successful Serena calls (ten symbol
queries and one overview), with returned definitions bound to pinned source.
These integrity assertions are separate from product correctness checks.

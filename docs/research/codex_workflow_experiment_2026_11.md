# Broader Codex workflow experiment: completed results

## Outcome

All **48 final coding outcomes across 24 scenarios and eight mechanisms** pass the frozen public/private checks: **480/480 requirement groups**. Both policies pass all three scenarios in every mechanism. This study therefore establishes **no measured accuracy gain** for the added workflows. It does establish their actual use, their submitted patches, and the cost and process differences observed in these runs.

Native Codex input, output and reasoning-token counts remain **unavailable**. Accordingly, the user's requirement for a repeat with actual Codex usage remains **open and blocked on counter-capable execution**, even though these correctness and observed-tool measurements are complete. The request/returned-text columns below are exact counts of recorded tool text under `o200k_base`, not native model usage. They cannot answer how much total inference or money a policy consumed. The separate [native-usage investigation](codex_native_usage_investigation_2026_11.md) records the attempted recovery and the new strict import gate. The [Qwen repetitions](expanded_feedback_experiment_2026_11.md) do have actual runtime input and generated-token counters.

The numerical source is [measured_results.json](../evals/codex_workflows_2026_11/measured_results.json); the derived pair comparisons and explicit stage units are in [policy_comparison.json](../evals/codex_workflows_2026_11/policy_comparison.json). The [protocol](codex_workflow_protocol_2026_11.md) was frozen before the first solver stage. Source ideas and upstream revision links are in the [repository review](repository_transfer_review_2026_11.md) and [tracker review](probabilistic_tracker_transfer_2026_11.md).

## What was tested

Fresh Codex contexts performed the implementation, diagnosis, note production and review. These were newly authored repository-style stress cases adapting inspected mechanisms, rather than full end-to-end deployments of the upstream projects. The comparison agents could search, edit, run public checks, and write their own tests; they were not restricted to a weak one-shot baseline.

| Source idea | Three scenarios | Comparison |
|---|---|---|
| Cognos hypotheses | Atomic C++ configuration, reservation ledger, retry dispatcher | Ordinary diagnosis versus explicit competing explanations linked to evidence |
| Cognos independent review | Event outbox, paginated sync, workspace manifest | Author self-review versus fresh reviewer, with identical actual Codex draft bytes |
| Probabilistic tracker selection | Cache promotion, migration gate, router promotion | Ordinary choice versus explicit incumbent, eligibility, regression and tie rules |
| Probabilistic tracker provenance | Build receipts, dataset reports, patch evidence | Ordinary evidence inspection versus explicit identity and dependency registry |
| Wizard diagnostics | Event digest, invoice export, webhook delivery | Raw logs versus bounded source-linked diagnostics with raw fallback |
| Wizard recovery | Catalog sync, cursor resume, release manifest | Ordinary continuation versus explicit artifact discovery and integrity validation |
| Codex fork memory | Archive manifest, notification digest, usage statement | Generic short handoff versus structured active-request/constraint/evidence memory |
| SlavaTask contracts | Group totals, percentile report, version registry | Ordinary implementation versus additional differential/metamorphic contract checks |

The task-memory arms used real fresh Codex note producers, each with the same 1,200-character allowance and at most three reads. Full history was still available to both coding agents. The review arms started from one real author draft per scenario, frozen and copied before either review. Each policy is charged the shared draft; physical totals count it once. The study does not isolate model independence from every difference in role wording and prior context.

## Measured cost and correctness

Time is the sum of recorded task spans, including inference between operations. It excludes bootstrap and gaps between stages and is affected by shared-host load. The two text columns measure visible tool traffic only. Neither is a substitute for actual model input or output tokens. Costs include the appropriate note-production or shared drafting stage.

| Mechanism | Policy | Complete | Groups | Charged seconds | Operations | Tool-request text tokens | Returned-tool text tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| Cognos: competing hypotheses | Comparison: `ordinary` | 3/3 | 30/30 | 222.472 | 18 | 8,180 | 12,617 |
| Cognos: competing hypotheses | Added mechanism: `hypotheses` | 3/3 | 30/30 | 312.264 | 25 | 9,523 | 9,816 |
| Cognos: independent review | Comparison: `author_review` | 3/3 | 30/30 | 280.896 | 27 | 7,069 | 10,361 |
| Cognos: independent review | Added mechanism: `independent_review` | 3/3 | 30/30 | 340.465 | 30 | 7,791 | 13,951 |
| Tracker: conservative selection | Comparison: `ordinary` | 3/3 | 30/30 | 171.071 | 16 | 5,265 | 11,534 |
| Tracker: conservative selection | Added mechanism: `conservative_selection` | 3/3 | 30/30 | 305.161 | 24 | 9,028 | 18,058 |
| Tracker: evidence provenance | Comparison: `ordinary` | 3/3 | 30/30 | 220.563 | 19 | 5,868 | 13,149 |
| Tracker: evidence provenance | Added mechanism: `provenance` | 3/3 | 30/30 | 216.178 | 19 | 8,151 | 15,550 |
| Wizard: bounded diagnostics | Comparison: `ordinary` | 3/3 | 30/30 | 180.125 | 20 | 4,181 | 14,093 |
| Wizard: bounded diagnostics | Added mechanism: `bounded_diagnostics` | 3/3 | 30/30 | 172.131 | 18 | 5,658 | 14,147 |
| Wizard: validated recovery | Comparison: `ordinary` | 3/3 | 30/30 | 195.499 | 18 | 4,229 | 7,105 |
| Wizard: validated recovery | Added mechanism: `validated_recovery` | 3/3 | 30/30 | 236.511 | 21 | 5,509 | 5,624 |
| Codex fork: structured memory | Comparison: `generic_memory` | 3/3 | 30/30 | 258.012 | 30 | 5,644 | 8,837 |
| Codex fork: structured memory | Added mechanism: `structured_memory` | 3/3 | 30/30 | 294.692 | 29 | 5,906 | 7,648 |
| SlavaTask: executable contracts | Comparison: `ordinary` | 3/3 | 30/30 | 214.899 | 19 | 4,365 | 5,513 |
| SlavaTask: executable contracts | Added mechanism: `executable_contracts` | 3/3 | 30/30 | 354.294 | 27 | 6,994 | 13,961 |

All final coding stages have a successful public check bound to the submitted source hashes. All 57 physical stages meet their recorded operation and time budgets. The raw collector field `physical_metrics.scheduled_tasks = 57` is retained unchanged for provenance; its unit is **stages**: 48 final coding outcomes, three drafts and six notes. It is not 57 independent coding tasks. The 51 final-public bindings correspond to the 48 final implementations plus three drafts.

Physical execution totals are 345 substantive operations, 57 controlling public-check invocations and 3,816.786 summed stage seconds. The request/returned-text proxy totals are 99,088 and 177,127 respectively. Shared drafting makes the sum of policy costs exceed unique physical work, as intended. Seventeen operations exited nonzero, including deliberately failing pre-edit checks and useful diagnostic failures; this is not a count of 17 coding mistakes. No timed-out or rejected operation was removed from the denominator. Two responses were truncated in display while raw output remained available.

## Findings by mechanism

### Hypotheses and independent review

The explicit hypothesis workflow used 25 operations versus 18 and 312.264 versus 222.472 seconds, with the same 30/30 groups. It returned less tool text but wrote more request text. Ordinary agents could infer and check the causes directly. These cases do not show that requiring a hypothesis ledger pays for itself. A ledger may still be useful when competing explanations are actually difficult to separate, but that benefit needs a task where the ordinary workflow makes a diagnostic error.

The author retained the three starting drafts during self-review. The fresh reviewer changed the paginated-sync implementation to validate a complete page before merging and to handle a non-object page payload. Both policies still passed 30/30 frozen groups. This is an observed code change, not an extra success or a new scored correctness claim. Independent review cost 340.465 charged seconds versus 280.896, including the same shared drafting work. The design avoids treating an extra model stage as free, but the small sample does not establish a general review benefit.

### Conservative selection and provenance

The ordinary selection workflow already inspected the candidate and check evidence. Adding an explicit conservative policy preserved the same correct outcomes and increased charged time from 171.071 to 305.161 seconds and operations from 16 to 24. Its three nonzero controlling checks were baseline failures before repair, not three final failures. Incumbent preservation remains a sound engineering rule where replacement can regress behavior; this trial does not show that the additional written procedure improved an already capable solver.

Both provenance policies excluded task-mismatched and stale receipts from current validation and grouped exact/derived duplicates as one historical execution. The ordinary agent also checked hashes and identity without being required to maintain a separate registry. The registry policy used the same 19 operations, slightly less observed time, and more request and returned text. A digest identifies bytes; it does not certify correctness or make dependent reports independent votes. The study supports keeping those checks in the infrastructure, without a measured gain from requiring an agent to restate them.

### Bounded diagnostics and artifact recovery

The diagnostics treatment used 18 operations versus 20 and 172.131 versus 180.125 seconds. Returned text was almost unchanged: 14,147 versus 14,093 proxy tokens. Raw fallback was used, so the supplied digest did not actually reduce the total returned-text volume in this comparison. No native-token saving can be inferred from either result.

Both recovery policies found and handled the problematic retained artifacts: a corrupt later catalog bundle, an absent cursor module, and a stale release receipt. Validated recovery returned less text (5,624 versus 7,105) but used more requests, operations and time (236.511 versus 195.499 seconds). It produced explicit `recovery_inventory.json` and `recovery_decision.json` artifacts without a measured additional correct task. This is a tradeoff in these traces, not proof that the explicit workflow is always slower or cheaper in tokens.

### Structured memory and executable contracts

Structured memory returned 7,648 versus 8,837 proxy tokens after charging note creation, while charged time rose from 258.012 to 294.692 seconds. Both agents read full history. All six notes met the length and read limits. The histories were short enough to fit; the study does not test real compaction or lost context. One structured-memory stage needed a disclosed administrative correction to a mistyped log-directory name; the original start and journal were preserved. Its delay remains in the task clock.

Both SlavaTask-inspired policies correctly implemented nearest-rank percentiles, totals before pagination, and immutable naturally ordered version records across the paired Python/JavaScript components. The explicit-contract policy performed extra differential/metamorphic work: 27 versus 19 operations and 354.294 versus 214.899 seconds. Recorded operation time was 66.220 versus 7.864 seconds, so a large part of the observed cost is visible tool work. The original SlavaTask PHP/Slim/Vue application was not run or patched. The useful proposal is one authoritative executable contract across engines; these three fixtures do not prove that generating additional checks always improves Codex.

## Quality beyond a binary pass

Across the paired final outcomes, **168/168 groups that originally passed remain passing**, and **312/312 originally failing groups are repaired**. All **300 author-tagged critical groups pass**. Critical tags vary by scenario and are not uniform severity weights. Groups within a task are related requirements, not 480 independent statistical samples. Patch scope and changed-line counts remain descriptive; a shorter patch is not automatically better.

A separate condition-blinded code review covers 24 frozen candidates: eight navigation candidates and sixteen broader candidates. Its concrete findings and focused post-hoc reproductions are in the [quality review](codex_quality_review_2026_11.md). That review found a traceback edge case missed by the original navigation checks. Its results supplement rather than rewrite the frozen primary scores. No additional defect was supported in the sixteen reviewed broader candidates; this bounded sample is not proof that all 48 implementations are defect-free.

## Evidence, audit and limits

The independent audit passes **14,312 artifact and arithmetic assertions** across this broader study and the navigation repeat. These are integrity assertions, not extra coding tests. It verifies the saved grading arithmetic, 448 frozen fixture hashes, raw request/return bytes, journal chains, counters, candidate patches, protected source, and all twelve draft/note attachments. No private grading began until all 48 final candidates were frozen. Original submissions and score files remain unchanged. See [independent_audit.json](../evals/codex_workflows_2026_11/independent_audit.json).

The audit found a reusable collector bug: a newly staged production file would have its added lines counted twice. No measured stage used such a file, and the saved patch statistics match independent calculations. The collector is repaired with focused offline regression tests after the study; these do not change old results. The independent audit also performs ancillary protected-input and attachment checks not all enforced by the collector itself; all passed. This distinction is retained as an implementation limit rather than retroactively claiming stronger collector enforcement.

The preserved workflow fixture freeze has SHA-256 `becb73393c4df5a72791b155f4a94c6e259b3936e426d57092faf4b4fa199fba`. The frozen recorder is `c246a38111ad09309c4dffd1eb5ceced98362f333ed4f303dcde61768d8156f1`. Evidence is archived with per-file SHA-256 digests in [evidence.tar.gz](../evals/codex_workflows_2026_11/evidence.tar.gz), with its digest in [archive_manifest.json](../evals/codex_workflows_2026_11/archive_manifest.json). Complete upstream clones, model weights and dependency binaries are excluded.

Each policy processed three cases in one solver context. Author self-review continued the draft context, while independent review used a fresh context. There are three cases per mechanism, rotated task order and a shared host. This is an engineering stress study, not a standardized or independently repeated benchmark. The frozen correctness ceiling and lack of native Codex usage prevent an accuracy or total-token-efficiency ranking. A useful next experiment needs harder unseen subsystem work, constraints that can actually be lost in long histories, and native counter capture that passes before any scored run. Simply repeating more proxy-only runs would not answer the user's token question.

# Harder multistep Codex experiments: output, time and quality

## Findings

The additional investigation did not recover native input, output or reasoning-token usage. Following the user's approved fallback, this study measures exact token counts of recorded authored request payloads with a pinned tokenizer, together with elapsed task time. These counts are reproducible visible-output measurements, not provider billing counters.

The harder study produced **24 primary final implementations**, with **528/528 named functional requirement-group observations passing**. Four shared first-stage implementations also passed 48/48 groups. This is another correctness ceiling for the tested Codex configuration; added tools did not demonstrate an accuracy improvement.

The cost comparison is more informative:

- Actual connected Graphify used **27,537 recorded output tokens and 911.417 summed seconds**, versus ordinary navigation's **28,518 tokens and 998.337 seconds**: 3.44% less recorded output and 8.71% less task time across four runs. Each individual metric improved in three of four pairs; both improved together in two pairs. This is a small, task-specific efficiency signal.
- Actual local Serena used **29,930 tokens and 1,083.718 seconds**: 4.95% more output and 8.55% more time. All implementations passed the functional checks, but one left an undeclared database file, so three of four also satisfied the workspace-integrity criterion.
- The explicit evidence workflow used **34,126 tokens and 1,004.430 seconds**: 19.66% more output with almost unchanged aggregate time (+0.61%). It produced source-linked evidence artifacts but no additional functional passes.
- The structured continuation pipeline cost **69,049 tokens and 2,189.420 seconds**, versus **65,378 tokens and 2,155.480 seconds** for generic continuation. Both preserved every first-stage requirement. However, **none of the eight primary note producers delivered a note**. These results do not measure the benefit of a successfully delivered compact handoff.

Only two distinct scenarios underlie each family, with two fresh-context repetitions. Percentages describe these runs, not a general expected speedup. All counts and individual outcomes are available in [the measurement tables](../evals/codex_multistep_2026_11/measurements.md) and [machine-readable metrics](../evals/codex_multistep_2026_11/metrics.json).

## What the token measure means

The new read-only usage investigation checked the exposed tools, installed CLI command tree, generated app-server protocol schema, documented usage interfaces and available local application surfaces. The schema exposes an optional thread-usage request, but no usable native counter was recovered. A single documented stdio initialization probe exited 1 after **6.418 seconds**, with no initialization response; the usage request was never sent. The specific stderr cause was not retained, so the earlier read-only-filesystem diagnosis is not attributed to this new probe. No model turn or new login was started. The complete safe observations are retained in [native_usage_followup.json](../evals/codex_multistep_2026_11/native_usage_followup.json).

For this experiment:

| Quantity | Recorded value or definition |
| --- | --- |
| Native model input tokens | Unavailable; JSON null |
| Native model output tokens | Unavailable; JSON null |
| Hidden reasoning, cached input, billing usage | Unavailable; no estimates substituted |
| Recorded authored-output tokens | Exact `tiktoken==0.12.0`, `o200k_base` counts of saved canonical request payload text |
| Included output | Start request, search/read requests, commands, emitted code and tests, notes/ledgers, accepted failures/retries and complete final reports |
| Excluded output surfaces | Received tool text/stdout, external provider responses, host JavaScript/CLI transport wrappers, bootstrap, hidden reasoning and the fixed final `FROZEN` acknowledgment |
| Canonicalization | UTF-8 sorted compact JSON, with top-level `external_response` removed; exact counted text and original request retained |
| Task time | Monotonic recorder start to finish, including inference between calls, tool execution and verification |
| Outside task time | Bootstrap, controller preparation, private assessment, auditing and publication |

Final source files are not counted a second time after their creation text has already been recorded. A failed request counts when its authored payload reaches the recorder. Requests lost before that boundary cannot be reconstructed reliably and trigger the explicitly declared instrumentation-repeat rule.

The metric is deliberately named `authored_output_tokens_o200k`. It does not reveal total model compute, input-context savings, cache discounts, hidden reasoning or money spent. Different request serialization and final-report verbosity can affect it. Tool output is not model-authored output, and asking the model to guess its input usage would not supply the missing counters. The native Qwen measurements from earlier studies use a different measurement surface and different tasks and are not pooled with these Codex counts.

## Harder tasks and experimental design

The [protocol](codex_multistep_protocol_2026_11.md) was frozen before solver inference. The new cases were authored to exercise coupled requirements across modules and sequential changes, rather than reuse the earlier six short navigation tasks or the post-hoc traceback defect.

| Family and case | Work required | Frozen final groups per run |
| --- | --- | ---: |
| Wizard graph snapshot query | Reconcile legacy and current directed edges; preserve precedence before filtering; use one read snapshot; implement shortest-hop traversal, direction, global ordering, bounded results and induced edges; integrate facade and registered tool validation | 20 |
| Wizard working-memory batch | Execute ordered operations atomically; preserve exact key identities and stable IDs; clean historical duplicates; apply final capacity rules; hydrate content; preserve scalar APIs; roll back failures; invalidate cache after commit | 22 |
| Field Sync continuation | First build atomic offline synchronization, versions, aliases, tenant/client replay, tombstones and queue ownership; then add complete-batch compaction, durable expired-replay identities, bootstrap/reset and scoped acknowledgment rewriting | 24, including 12 earlier requirements |
| Lease Workflows continuation | First build deterministic DAG/resource scheduling, claims, retries, immutable receipts and atomic administration; then add renewal, explicit expiry reconciliation, stale-attempt fencing, cascade cancellation and legacy snapshot migration | 24, including 12 earlier requirements |

Navigation uses the same unchanged **40-file WizardErasmus source closure**, pinned to commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`. Each of four conditions solves both new requests twice: ordinary source tools; actual connected Graphify; actual local Serena/Pyright; or an explicit requirements/evidence ledger. Every run has a budget of up to 40 substantive operations, 600 seconds and at most four controlling public checks. The ordinary agent can search, inspect, edit and write its own diagnostics; it is not restricted to one answer.

The two continuation cases are authored repository-style systems with twelve production modules each. For every case/repetition, one actual first-stage author freezes its implementation under a 30-operation, 480-second and four-public-check budget. Two fresh note producers receive that same implementation and history, but not the upcoming request. Each has allowances of three reads, one write, 120 seconds and a 1,800-character note limit. Fresh final agents then receive the same actual draft, their corresponding note, the new request, and the same full earlier public history and executed visible trace. Both have budgets of 40 operations, 600 seconds and four controlling checks. The structured condition makes contract preservation, evidence identity and source-bound verification explicit. It is a bundle of repository-derived practices, not an isolated causal estimate for every idea in Cognos, the tracker, Wizard, Codex or SlavaTask.

All solvers use fresh contexts with no model override. Fixture authors do not solve their own tasks. The provider checkpoint identity, sampling seed and stable latency controls are not exposed. Trials share the available CPU host; concurrency and service variation remain timing limitations. No new Qwen inference or 27B execution occurred in this follow-up.

Reference implementations passed the frozen requirements and twenty semantic mutants were rejected before inference. Independent preflight reviewed the task/checker relationship, source scope and information separation. Public checks expose four groups per coding stage; private checks remain unavailable until every planned and supplementary final candidate is frozen. Assessment runs on saved copies, not on solver workspaces. The all-candidate freeze preceded every private assessment.

## Navigation: output and time with unchanged functional scores

Each row below is four runs: two cases × two repetitions. Times are sums of the measured task clocks.

| Condition | Functional tasks | Requirement groups | Tasks also meeting integrity | Output tokens | Seconds | Output vs ordinary | Time vs ordinary |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 4/4 | 84/84 | 4/4 | 28,518 | 998.337 | — | — |
| Graphify | 4/4 | 84/84 | 4/4 | 27,537 | 911.417 | −3.44% | −8.71% |
| Serena | 4/4 | 84/84 | 3/4 | 29,930 | 1,083.718 | +4.95% | +8.55% |
| Evidence ledger | 4/4 | 84/84 | 4/4 | 34,126 | 1,004.430 | +19.66% | +0.61% |

Graphify was genuinely invoked once per run: four connected `query_graph` responses, all bound to the pinned repository/commit and filtered to the source closure available to every condition. Eleven returned nodes outside that closure were omitted across the two memory runs. Caller-reported query durations were retained; their total was 8.519 seconds and is already inside task time. This measures query-time use of an existing index, not the cost of building or maintaining an index for a new repository. It also does not test every Graphify operation.

Serena made eight successful allowed language-server calls across four runs, using the configured adapter and isolated runtime state: two graph lookups in repetition 1, three in repetition 2, two memory lookups in repetition 1 and one in repetition 2. The calls are supported by saved, hash-bound requests, reports and recorded stdout, not inferred from the agents' claims. Initial adapter startup and any project-metadata handling are inside the task clock. A warm shared service could have a different cost, but that configuration was not tested.

The memory/Serena repetition 2 candidate left a 315,392-byte `wizard_state.db` at the trial root. It failed the declared file-membership rule, while passing all 22 functional groups. The artifact and hash are preserved. It was neither cleaned after finish nor rerun for a more favorable outcome. This is one observed workspace-hygiene violation, not evidence that Serena generally produces incorrect code.

### Paired variation

These are treatment-minus-baseline deltas. Negative token/time differences favor the treatment. Each median and range contains four paired runs, from two scenarios.

| Comparison | Median output-token delta | Output range | Median seconds delta | Seconds range |
| --- | ---: | ---: | ---: | ---: |
| Graphify − ordinary | −336 | −378 to +69 | −26.856 | −44.301 to +11.094 |
| Serena − ordinary | +355 | −201 to +903 | +16.735 | −8.681 to +60.592 |
| Evidence − ordinary | +1,466 | +386 to +2,290 | +9.314 | −41.774 to +29.240 |
| Structured − generic pipeline | +1,093 | −331 to +1,816 | +18.938 | −34.485 to +30.550 |

![All paired output and time differences](../evals/codex_multistep_2026_11/paired_cost_differences.png)

Graphify's first graph run saved output but took longer; its second graph run was faster but emitted slightly more output. Both working-memory repetitions improved both measured costs. Evidence-ledger output increased in all four navigation pairs, while its timing moved in both directions. These patterns support selective use and further measurement, not a blanket claim that any workflow is universally faster.

## Continuation: preservation succeeded; note delivery failed

All four actual shared drafts passed 12/12 first-stage groups. Every final continuation preserved those twelve groups and passed twelve new ones. Each policy therefore retained **48/48 achieved earlier group instances** and passed **96/96 total groups**. No first-stage regression was detected by the frozen checks.

| Cost scope, four final outcomes per policy | Generic output | Structured output | Generic seconds | Structured seconds |
| --- | ---: | ---: | ---: | ---: |
| Final continuation only | 30,686 | 33,355 | 957.147 | 952.483 |
| Full draft + note attempt + continuation | 65,378 | 69,049 | 2,155.480 | 2,189.420 |

The full structured pipeline emitted 5.62% more output and took 1.57% more summed time. The final coding stages alone had nearly equal total time, with structured continuation 4.664 seconds lower. Charging the note writers changes that total; omitted helper costs would give a misleading comparison.

All eight primary note producers used their three reads and single write attempt, then failed a pre-write length assertion. No compliant note file was created. Their proposed notes measured 1,825–1,913 characters against the 1,800-character cap. The completed writers commonly missed the limit by only tens of characters, but that still meant no delivered artifact under the declared protocol. The failure is retained as **0/8 successful primary note deliveries**, not excused as an approximate success. The eight attempts cost **11,438 recorded tokens and 541.461 seconds**.

Before the affected continuations or any private assessment, the [operational addendum](codex_multistep_operational_fallbacks_2026_11.md) specified an exact empty handoff file, explicit missing-note attachment metadata and continued access to the existing full history/trace. No reference note, truncated note or unrestricted producer final report was substituted for the missing file. The two policies therefore compare downstream process behavior after a failed note stage. They do **not** establish whether a usable compact task-memory note helps, or whether structured notes outperform generic notes.

A practical design lesson is to make bounded artifact delivery reliable: reserve a repair opportunity, aim comfortably below the cap, validate the exact encoded artifact before accepting it and preserve an explicit failure state. Those changes are engineering recommendations from this observed failure, not successful interventions measured in this study. They were not retroactively applied to the frozen runs.

## Quality beyond a single solved flag

The assessment keeps separate columns for functional groups, whole-task functional success, source/workspace integrity, budgets, treatment delivery and retention of earlier requirements. All 24 final candidates met time/operation budgets. All passed the functional groups; 23 also met integrity. Missing notes remain failed treatment delivery even though their consumers produced correct code.

Public-check evidence is also tied to the exact final source/helper hashes. The evidence arm retained that binding in 4/4 navigation runs, compared with 3/4 ordinary, 3/4 Graphify and 2/4 Serena. Among final continuations, structured retained it in 3/4 and generic in 0/4. This is an operational evidence measure, not a new coding score: adding or changing a permitted helper/test after the exact controlling check can break the strict binding, and a differently spelled but equivalent check invocation is not counted as the controlling command. The independent private checks still exercised each final frozen candidate. These observations support automatic final-source verification; they do not prove better software from the ledger format.

No quantitative maintainability or human code-quality score was assigned in this follow-up. Self-authored test counts are not treated as comparable quality scores, because agents can choose different test granularity. Passing 528 related groups does not create 528 independent tasks or demonstrate absence of all defects.

## Complete cost accounting and instrumentation repairs

The planned design contains 36 physical roles: 24 final outcomes, four shared drafts and eight note stages. Six additional attempts were required for actual lost request payloads. The [capture-repair addendum](codex_multistep_capture_repair_2026_11.md) was declared before private grading and requires a fresh whole attempt from the initial source, same condition and budget, without feedback. Primary results use the replacement's entire outcome and measurements. Original correctness is never paired with replacement cost.

Four supplementary navigation candidates and two supplementary note attempts remain preserved. The four supplementary coding candidates also passed their 80 functional groups, but do not enter the primary 24-outcome denominator. Functional failures, overlong notes and the undeclared database file never justified replacements.

An optional safe transport-serialization template was supplied partway through the study to later, unstarted and repeated stages; earlier complete captures were retained. Its rollout identities and timestamps are recorded. It changed neither the canonical token definition nor task budgets, but its contribution to timing or request-writing behavior is not isolated from run order.

| Accounting view | Stages | Recorded output tokens | Summed task seconds |
| --- | ---: | ---: | ---: |
| Primary final coding stages | 24 | 184,152 | 5,907.533 |
| Primary shared drafts | 4 | 29,474 | 946.904 |
| Primary note attempts | 8 | 11,438 | 541.461 |
| All primary physical roles | 36 | 225,064 | 7,395.899 |
| Supplementary instrumentation attempts | 6 | 32,371 | 1,057.365 |
| All physical stages | 42 | 257,435 | 8,453.264 |

The final row is the **captured subtotal**, not a reconstruction of the missing payloads in six original attempts. Primary captures are complete for the declared measurement surface; physical all-attempt capture is explicitly incomplete. The 42 stage clocks sum to 140.888 minutes of agent work. The span from first recorder start to last finish was about 65.054 minutes, because stages ran concurrently and orchestration introduced gaps. Neither sum includes fixture development, the independent audit or publication. Private candidate grading added 9.815 controller seconds, excluded from solver costs.

Shared drafts are counted once in physical totals but charged once to each competing policy in the full-pipeline comparison. Adding the two policy totals would double-count the same draft work. Recorded operation failures include purposeful negative tests and validation refusals; they are not all model mistakes.

### Transparent provenance-parser correction

The initial collector recognized a Serena invocation only when the adapter appeared in top-level command arguments. All four agents invoked it inside recorded Python wrappers. This caused false missing-tool classifications, despite preserved actual provider evidence. Root inspection and the independent auditor found the discrepancy after grading.

The original assessment, scores and raw records remain unchanged. A separate [Serena provenance erratum](../evals/codex_multistep_2026_11/serena_provenance_erratum.json) binds each recorded wrapper to its configured adapter, project and isolated state; checks request/report hashes and frozen work artifacts; and confirms the eight successful permitted calls. A distinct audited summary corrects only tool-provenance/treatment metadata and related totals. Tokens, times, functional scores, budgets, parent charging and the database-file integrity finding are unchanged. The report and compact exports use that audited interpretation. No candidate was rerun or regraded for this correction.

## Implications for Cognos and local Qwen systems

The source-derived ideas remain useful as concrete engineering options, with different evidentiary status:

| Mechanism | What this work supports | What it does not establish |
| --- | --- | --- |
| Graphify navigation | A modest output/time reduction across these paired multistep navigation runs, with pinned, scoped responses | General accuracy gain; input-token savings; net benefit including index construction; transfer to Qwen |
| Serena symbol tools | Successful real semantic lookups; reproducible requests/responses; isolated startup included in timing and one observed workspace-integrity violation | A net cost or quality improvement on these cases; performance of a warm service |
| Cognos/tracker/SlavaTask evidence and contracts | Explicit source identity, acceptance conditions and retained verification artifacts; useful auditability | A measured increase in coding correctness or calibrated model confidence |
| Codex-style task memory and structured continuation | Successful preservation by the downstream solvers with full history available | Benefit from compact notes, since delivery failed in every primary note stage |
| Wizard/Pi artifact handling and executable feedback | A concrete need to bind checks to final bytes and preserve failed artifacts and complete costs | That more diagnostic text or more tool calls automatically improve a model |

For a local-model controller, the immediate priorities are exact artifact delivery, source-bound tests, strict typed tool inputs, reliable bounded handoffs and measured retrieval selection. These improve the surrounding execution system; they do not change model weights. The earlier native-counter Qwen repeat still found 7B at 12/16 versus 1.5B at 3/16 on its own matched coding suite, but those are different tasks. This follow-up gives no numerical prediction for 27B and no evidence of training benefit. See [the previous Qwen comparison](expanded_feedback_experiment_2026_11.md) and [repository transfer review](repository_transfer_review_2026_11.md) for their separate scope.

The next scientifically useful test would reduce the observed correctness ceiling with a separately frozen set of genuinely longer, less specified repository changes and reliable note transport, then measure native usage on a supported runner. That is a future experiment, not a condition for interpreting the completed output/time study honestly.

## Reproduction and evidence

- [Frozen protocol](codex_multistep_protocol_2026_11.md), [capture-repeat rule](codex_multistep_capture_repair_2026_11.md), [operational fallbacks](codex_multistep_operational_fallbacks_2026_11.md).
- [Compact metrics](../evals/codex_multistep_2026_11/metrics.json) and [every final, ancillary and supplementary measurement](../evals/codex_multistep_2026_11/measurements.md).
- [Independent audit](../evals/codex_multistep_2026_11/independent_audit.json) and [Serena provenance correction](../evals/codex_multistep_2026_11/serena_provenance_erratum.json).
- [Evidence archive inventory](../evals/codex_multistep_2026_11/archive_manifest.json) and [evidence archive](../evals/codex_multistep_2026_11/evidence.tar.gz), containing original and audited summaries, raw counted requests, operation journals, receipts, source snapshots, attachment identities and grading results. Unchanged complete upstream source copies use pinned-commit/hash reconstruction; modified source and authored fixtures remain preserved.
- `tools/codex_multistep_tool.py`, `tools/summarize_codex_multistep_metrics.py`, `tools/collect_codex_multistep_trials.py`, `tools/export_codex_multistep_results.py`, `tools/plot_codex_multistep_results.py` and the audited-erratum application helper reproduce the measurement and reporting path. The first collector output is retained to make its provenance-detection limitation explicit.

The recorder, collection gates and restricted provenance correction passed sixteen focused offline tests in the final combined validation. These checks cover payload accounting, rejection/time limits, source/check identity, Graphify display filtering, all-final grading gates, parent charging and correction-scope protection. They are tooling regressions, not additional coding outcomes. Reproduction of saved accounting does not imply deterministic reproduction of agent generations or service latency.

All experiment timestamps are retained in UTC. The published Cognos change remains in an open draft PR; these experimental candidate patches were not applied to the other production repositories.

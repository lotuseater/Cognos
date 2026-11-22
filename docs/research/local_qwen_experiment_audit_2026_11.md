# Independent audit of the local Qwen transfer experiments

Review date: 2026-11-22. Model: Qwen2.5-Coder-1.5B-Instruct Q4_K_M, CPU inference.

## Executive Summary

**Share with caveats.** The recorded results support narrow conclusions about these frozen workflows. The numerical summaries reconcile with the task records and runtime journals. The repository-context study improved complete success from **0/8 without helper definitions to 1/8 with each retrieval method**. It did not establish a complete-task advantage for relationship retrieval or Serena over scoped text search. Their five additional passing assertion groups all came from one still-incomplete task. [E1]

The original feedback workflow passed **2/8 tasks under every policy**, with repair output dominated by copied delimiter identifiers and an additional escape-processing defect. After repairing those interfaces, the same-task diagnostic again passed **2/8 under every policy**. Each repair policy attempted six repairs and completed none successfully; partial correctness declined from 53/80 groups to 52/80. These observations support retaining the direct baseline and treating bounded repair as unproven for this model/configuration. The corrected run is development after observing the original failures, not fresh held-out validation. [E2, E3]

The implementation improvements are useful independently of a positive quality result: literal code escapes are preserved at the CLI boundary, invalid outputs remain visible, candidates and checks are retained, and source context is delivered through auditable methods. These experiments do not measure the quality of the full Pi, Codex, WizardErasmus, SlavaTask, or Cognos TeamOrchestrator runtimes, and they contain no 27B inference or training.

## 1. Scope and independent checks

This audit inspected the feedback and navigation runners, shared extraction/grading code, frozen fixtures and manifests, actual Serena responses, retained prompts and answers, runtime journals, and generated candidates. It independently recomputed the consequential counts, denominators, call totals, timing sums, and prompt comparisons. It did not launch model inference, change official scores, strip output markers, or repair candidate code.

An independent fixture reviewer checked specifications and reference implementations, including nonmutation cases and current/legacy helper disambiguation. Before generation, that review prompted clarification of simultaneous string edits and strengthening of a navigation clamp-tie case. The frozen feedback references passed 24 public plus 56 hidden groups; navigation references passed 56 groups. Reference success validates those checks against the intended implementation, not the completeness of the specification or model correctness. [E1–E3, E5]

| Recorded experiment | Physical model calls | Generation/process seconds | Post-preparation loop seconds | Assessment status |
|---|---:|---:|---:|---|
| Feedback v1 | 28 | 157.578 | 161.441 | Original run, affected by identified interface failures |
| Feedback v2 | 28 | 161.434 | 165.545 | Post-discovery diagnostic on the same eight tasks |
| Repository navigation | 40 | 377.648 | 380.572 | Separate, newly authored eight-task source-context pilot |
| Total | **96** | **696.660** | **707.558** | These totals count physical calls once |

The time columns exclude preparation, dependency installation, builds, and reference validation performed before the measured loops. Generation/process time includes CLI/model startup and excludes grading and context preparation. It is not full deployment cost. This audit found matching start and finish journal events for all 96 calls, successful runtime responses, and API messages matching the saved prompts. That last check establishes the API boundary; the downstream CLI behavior is addressed separately below.

## 2. Feedback controls are comparable within their declared scope

The two repair policies share the exact initial draft and the same public-failure gate. Each makes at most one additional 512-token-ceiling call. Generic self-review receives the fact that public checks failed; execution feedback additionally receives up to three actual public diagnostics, each capped at 160 characters. Every arm receives the same public examples. Hidden candidate grading starts after all generations and selections finish. [E2, E3, E5]

The correct comparison is therefore **detailed execution feedback versus coarse-feedback review**, rather than feedback versus no feedback. Feedback prompts differ in information and length. Equal output ceilings do not imply equal input tokens, actual generated tokens, latency, or total compute. The 1,024-token direct control matches the largest declared output allowance per task, while using one call rather than two.

### Corrected same-task diagnostic

| Policy | Complete tasks | Public groups | Hidden groups | Policy calls | Generation/process seconds |
|---|---:|---:|---:|---:|---:|
| Initial, ceiling 512 | 2/8 | 14/24 | 39/56 | 8 | 42.339 |
| Generic self-review | 2/8 | 14/24 | 38/56 | 14 | 79.158 |
| Execution feedback | 2/8 | 14/24 | 38/56 | 14 | 81.152 |
| Direct, ceiling 1,024 | 2/8 | 14/24 | 39/56 | 8 | 43.463 |

Policy totals charge the shared initial generation to each policy. Their sum is not physical execution cost. There were 28 physical calls in this run, rather than the 44 calls obtained by summing policy charges. All table values were recomputed from the selected-attempt records and agree with the stored report. [E3]

The successful initial functions were `nearest_greater_distance` and `flatten_levels`. Both repair policies kept those answers without another call. A fully passing initial candidate necessarily passes the public gate, so **zero full-task regressions is guaranteed by this selection rule**; it is not independent evidence of reliable repair. No initial public-passing/hidden-failing case occurred in this sample, although the gate would leave such a case unrepaired.

For five of the six repaired tasks, both repair responses have the same Python AST as the initial candidate. The two `apply_splices` repairs change the AST by adding bounds checks, but keep the incorrect original-coordinate algorithm and additionally fail `insert_into_empty`. This accounts for the one-group hidden regression. All eight direct-1,024 candidates match their corresponding initial candidates byte for byte. The larger ceiling changed no answer in either run. [E2, E3]

### Why the original run must remain separate

In v1, each repair policy dropped from 53/80 to 20/80 groups. All twelve repair responses copied the prompt's `BEGIN_CURRENT_CANDIDATE` and `END_CURRENT_CANDIDATE` identifiers. Eleven parsed but raised `NameError`; one also contained an invalid string literal. This was an output-boundary failure, not twelve independent demonstrations that an algorithmic repair was worse. The official evaluator appropriately retained those failures. [E2]

V2 changes both candidate framing and CLI escape handling after those failures were observed. It removes marker copying and syntax failures, but still demonstrates no complete repair on these reused tasks. The improvement in partial groups from v1 to v2 cannot be attributed solely to execution feedback: both the generic-review and detailed-feedback conditions improve together, and two interface changes were made. The v2 manifest explicitly labels the run `post-discovery same-task diagnostic`. Its inherited reference to “fresh tasks” describes their creation before v1, not a new assessment sample.

## 3. Navigation shows a small context benefit, with no complete-task graph advantage

| Condition | Complete tasks | Groups passed | Mean added source tokens | Generation/process seconds |
|---|---:|---:|---:|---:|
| Target only | 0/8 | 12/56 | 0 | 47.464 |
| Scoped lexical search | 1/8 | 26/56 | 394.00 | 67.250 |
| Broad lexical search | 1/8 | 26/56 | 1,433.75 | 126.021 |
| Local relationship traversal | 1/8 | 31/56 | 407.25 | 69.899 |
| Actual Serena definitions | 1/8 | 31/56 | 407.25 | 67.013 |

Every condition contains all eight tasks and seven assertion groups per task. Every call used temperature zero, context size 4,096, and an output ceiling of 512. All 40 responses were parseable by the common extractor, with no runtime failures or generation timeouts. Thus the observed differences here concern functional behavior, rather than a condition receiving more calls or losing its outputs to a prose finalizer. [E1]

All four retrieval conditions solve the same task, `collect_results`. Relationship/Serena's five-group advantage over scoped lexical search is entirely `reconcile_manifest`, which rises from 1/7 to 6/7 but still omits required name sorting. The lexical context already contains the parser's dictionary-return docstring and complete return statement. Its generated tuple-unpacking error therefore cannot be explained simply by missing API information. Packaging, ordering, and completeness of surrounding source differ, and this one observation does not identify which difference caused the changed output.

Other failures include mutating tuples, misunderstanding helper return shapes, failing to accumulate retry delays, modifying caller-provided state, and normalizing values after rather than before uniqueness checks. Relevant source was often available, but the generated program still violated the contract. Partial groups describe these failures; they are correlated checks, not independent trials or a calibrated success probability.

### Tool fidelity and baseline fairness

The primary lexical baseline is import-aware and scoped to the known helper files plus one import level. Its context is close in size to the structural conditions. The broader lexical condition is an additional diagnostic; its extra length, irrelevant matches, and changed ordering vary together. The observed longer generation time should not be presented as a general statement that graphs outperform text search.

The local relationship method is an AST definition/import/named-call traversal. It is inspired by a graph-retrieval pattern and does not execute the Graphify service. Its limited Python traversal is not evidence about C++ indexing, dynamic calls, or production-scale repositories. Both it and Serena use public target imports as seeds; the fixture metadata is checked against this source-derived list, rather than supplying oracle-required symbols. [E1, E5]

The Serena arm makes **22 real, recorded `find_symbol` calls**. This audit compared all 22 returned bodies with their source-file ranges and found no mismatch. Every relationship/Serena prompt pair is byte-identical, and all eight corresponding answers are identical. This supports faithful delivery through the two backends under the same host selection policy. It does not create two independent algorithm comparisons. Qwen did not select or issue tool calls.

The corpus is a small, newly authored Python project with 26 public files. Tests and reference implementations reside outside that corpus. The source and implementation hashes remained unchanged through inference. General algorithm families recur across the custom suites, and newly written tasks do not establish independence from pretraining material.

## 4. Prompt transport and token accounting

The pinned llama.cpp source defaults `escape` to true and conditionally applies `string_process_escapes` to the loaded user prompt. The original Cognos invocation omitted `--no-escape`. A saved Python backslash literal could consequently be changed before tokenization. The patch correctly disables that reinterpretation. [E4]

The verification has three distinct scopes:

1. A recording executable, called by the actual Cognos runtime, verifies exact UTF-8 prompt-file bytes before CLI parsing, required flags, quoting of paths with spaces, response handling, and cleanup. The old executable fails the new regression.
2. Three real pinned-tokenizer probes demonstrate that escape processing changes token IDs and that literal-mode file input agrees with literal standard input for those probes. They perform no model inference.
3. Pinned source inspection confirms the flag controls the prompt transformation. It also shows that CLI `-f` and `-sysf` remove one terminal newline, and the tokenizer's file path has distinct loading behavior. Neither the recorder nor the tokenizer probe alone proves complete byte identity of final model input.

The navigation token counts are exact GGUF tokenizations of the retained user text. They exclude system/chat-template tokens and are not measured final input usage after all CLI processing. Actual generated-token usage and finish reasons are unavailable. The 1,500-token context limit is a maximum, not an equal-token allocation, and saved prompts are not padded to it. These qualifications are sufficient for comparing the recorded context packs; they prevent stronger claims about equal total compute or exact end-to-end token consumption.

## 5. Conclusions that the evidence supports

**Supported:** compact source delivery solved one additional task in this source-dependent pilot; the structural/Serena packs improved partial correctness on one other task; the two bounded repair policies showed no complete-task improvement, including after the interface fixes; scoped lexical search was already competitive on the primary outcome.

**Not established:** general coding accuracy gains, a universal benefit or failure of execution feedback, superiority of Graphify/Serena over all text-search strategies, a benefit from running the full reviewed repositories, performance of a 27B model, or training/continual-learning improvements.

A useful next evaluation would retain the fixed transport and artifact handling, freeze a selection/repair policy, and use another task set drawn from the intended repositories. If learned confidence or selection is added, it needs separate development data and untouched final task families. Treat tests, repeated critiques, and duplicate candidates as dependent evidence unless an explicit analysis justifies otherwise. These are recommendations for future measurement, not results claimed by this audit.

## Evidence and reproduction

The durable [combined summary](../evals/local_qwen_transfer_2026_11/summary.json) and [raw evidence archive](../evals/local_qwen_transfer_2026_11/results.zip) are the controlling measurement sources. The experiment reports provide fuller context: [navigation](repo_navigation_experiment_2026_11.md) and [feedback](repo_feedback_experiment_2026_11.md).

| Reference | Controlling evidence |
|---|---|
| E1 | Archive `navigation/prepared.json`, `serena_results.json`, contexts and frozen fixture; `navigation/inference/results.json`, `summary.json`, implementation snapshots, per-call runtime journals, candidates, and grading records |
| E2 | Archive `feedback_v1/report.json`, frozen manifest/fixture/runner, `selections_before_hidden_grading.json`, per-attempt records and runtime journals |
| E3 | Archive `feedback_v2_diagnostic/report.json`, frozen manifest, per-attempt records, runtime journals, and `postrun_analysis.json`; the same feedback fixture hash as v1 |
| E4 | Archive `transport_verification/`; [runtime regression](../../tests/test_runtime_prompt_transport.py); pinned llama.cpp [escape default](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/common.h#L583-L590), [escape processing](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/arg.cpp#L928-L935), and [prompt-file newline handling](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/arg.cpp#L1773-L1790) |
| E5 | [Feedback runner](../../tools/repo_feedback_benchmark.py), [navigation runner](../../tools/repo_navigation_benchmark.py), [common grader](../../tools/coding_benchmark.py), and the matching frozen snapshots inside the archive |

Independent audit input fingerprints:

```text
feedback_v1/report.json
06ca8c776ba5aea46b9664d6361545e6aa8c499a4160f85f63c3f3e31b29313a
feedback_v2_diagnostic/report.json
5dc3411dee534ef2daed11e378b675e626797acb1cbf27aa0f7f5f906909b160
navigation/inference/summary.json
38f6861e8ea0917839ae7b1de2a4cf04f0ff8c071d2f38a826b064d71599249f
navigation/inference/results.json
feeb0468b43d6997ec4880d8270663d7516348083e5b3ec458d25fb50b9c817d
```

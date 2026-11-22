# Probabilistic Tracker: verified source review and transfer to local coding models

Review date: 2026-11-22. Scope: retained source inspection and integrity checks.

## Executive decision

The previously discussed **Probabilistic Tracker** has been identified through its retained source archive. It is a C++ visual-tracking system with an experimental risk-based output selector, evidence journals, and prospective experiment controls. No corresponding GitHub URL was established in this review.

Its most useful contribution to Cognos is a disciplined separation between **producing an answer, collecting evidence, choosing an output, and assessing an experiment**. The selector preserves the incumbent on unsupported inputs or errors; evaluation records bind the exact candidate and assessment; label roles and complete costs remain explicit. Those mechanisms are suitable design references for a local coding assistant. The tracker’s learned coefficients, geometric features, and historical tracking results do not establish a coding benefit. [S1–S6]

| Priority | Transfer | First useful implementation | Success criterion |
|---|---|---|---|
| 1 | Preserve the incumbent and select an explicit artifact | Keep generated code immutable; choose a candidate only after checks bound to its exact bytes and task contract | No prose replacement of code; failed repair leaves the original available; every selection is attributable |
| 1 | Separate development evidence from final assessment | Version task contracts, public diagnostics, private grading, and candidate hashes independently | Private grading never enters prompts, repair feedback, retrieval, or selection |
| 1 | Complete cost and attempt accounting | Record model loading, inference, checks, repair, failure, and orchestration costs without overlapping charges | Report task success together with calls, tokens, elapsed time, and failed attempts |
| 2 | Evidence-aware bounded repair | Use public compiler/test diagnostics for at most one initially specified repair | Compare against equal-budget direct generation and blind retry on fresh tasks |
| 3 | Learned selection or calibration | Collect separate development data for the new coding endpoint before fitting any selector | Evaluate calibration and actual selection utility on untouched task families |

This review adds a research document. It does not add a tracker backend, a calibrated coding selector, or a trained model to Cognos. Small-model experiments are reported separately; the existing [coding benchmark](../coding_benchmark_2026_11.md) describes the earlier Cognos pilot.

## 1. Source identity and verification

The exact title search resolved [main_g0_adopted_selector_source_20261019.tar.gz](https://chatgpt.com/library?file_id=libfile_f4b708221d7c8191a32b5b3396718e04&account_id=personal). The archive was materialized using the supported file-transfer route and inspected locally.

| Item | Verified value or explicitly attributed record |
|---|---|
| Compressed size | 2,571,511 bytes |
| Archive SHA-256 | `86b41a1628b2893122e828be98c048fdf590fe10ada2f181d4ab8265da0c92a9` |
| Archive members | 886; all regular files or directories, with no absolute paths or parent traversal |
| Uncompressed regular-file bytes | 12,045,990 |
| Internal integrity check | All 712 entries in `SHA256SUMS` matched |
| Recorded adopted development commit | `e15a9562933731c98e4db60398eaaea812e2ab58` |
| Recorded measured core commit | `b45cea25908fc251811dda199e4d9b659c3a1e0f` |
| Historical policy identity | `native_fallback_v1`, generic default off |

The commit identities come from the archive’s custody records. The snapshot has no complete Git history; its incremental bundle requires a base object graph that is absent. The integrity checks authenticate these retained bytes against the supplied archive receipt and internal manifest. They do not independently reproduce the historical experiment or prove the provenance of every earlier measurement. [S1]

The archive distinguishes 690 retained source/runner/rollback files from its broader 712-file checksum manifest. It contains model rows and historical receipts but omits videos, labels, raw per-frame scientific outputs, native binaries, and several optional project files. No tracker code, build recipe, test executable, training job, or historical runner was executed during this review.

## 2. Mechanisms verified in the source

### 2.1 An output selector with narrow authority

`native_fallback_v1` receives an existing main result and a native alternate. It has no mutable tracker or model-training state. Its disabled branch returns the original without evaluating features or loading through the supplied evaluation callback. Unsupported main results, missing or nonfinite risk, exceptions, and ties at 0.5 preserve the original. A switch requires risk strictly above 0.5 and a final valid alternate bound to the same current capture and pixel identity. [S2]

The probability calculation itself has a restricted support domain: a complete supported solve, rank four, a finite nonnegative objective, and 4–32 scalar rows. Its two transformed features are `log1p(J/(0.5*m))` and `log1p(m)`, standardized by a frozen model before a numerically stable logistic calculation. These are geometric residual/support features. A finite output in `[0,1]` is a numerical property, not proof of calibration for another endpoint. [S2]

The contract-test source explicitly covers threshold neighbors, missing/NaN/out-of-range probabilities, wrong capture/provenance/pixel identity, invalid boxes, incomplete updates, invalid features, and exception preservation. It also compares native state before and after selection. These are observed test definitions, not newly executed results. [S3]

For coding, the analogous identity is the tuple **task contract + repository revision + candidate content hash + execution/check record**. A check of draft A must not authorize draft B. Selection should return the chosen code artifact directly. Any explanation can refer to that artifact without transforming its contents.

### 2.2 Evidence retention is separate from selection

The journal hashes input, raw evidence, native/provider records, outputs, ownership, and policy records per frame. Full and compact modes are compared by semantic receipts. On mismatch, it retains actual operands before refusing the compact result. Writes use create-only files with checked writes and flush/close behavior; retention has explicit capacity limits. [S4]

This provides a useful pattern for model experiments: retain prompt bytes, model/revision, decoding settings, candidate bytes, parser output, public diagnostic feedback, selection reason, and final result. A compact rerun should have enough identity to show what was reused, while mismatches retain inspectable evidence.

These controls address identity and reproducibility. They do not turn multiple correlated observations into independent evidence. In particular, repeated critiques from one model or overlapping tests must not be counted as independent confirmations merely because they have different record IDs.

### 2.3 Learning and assessment have distinct identities and roles

The prospective policy creates separate training and assessment fingerprints. Training identity includes data, split, features, model, implementation, and search. Assessment identity additionally includes candidate artifact, assessment data, baseline, objective, safeguards, and scoring mask. Changing a seed label or run name alone is insufficient to create a new effective experiment. [S5]

The validation connection accepts only a named fold’s tuning labels and choices. It verifies the exact current model bytes, checks that supplied tuning choices match predictions, excludes fit/report rows from that checkpoint’s scoring mask, recomputes the original gate, and appends an immutable record. An unchanged repeat of a closed attempt does not append or charge another experiment; a changed record under the same attempt identity is rejected. [S6]

This is directly relevant to the earlier Cognos pilot: preserving every planned task and every failed output prevents an apparently improved workflow from hiding format failures or discarding difficult cases. The tracker’s evaluation code keeps missing predictions in its scheduled denominator and distinguishes prespecified unscorable rows from unexpected missing labels. A coding adaptation should similarly distinguish failed code, timeouts, unavailable tooling, and invalid tasks under rules frozen before scoring. [S5]

### 2.4 Research readiness is not automatic promotion

The prospective layer uses explicit states such as `Promising`, `Inconclusive`, and `DormantNoGain`. It records external support declarations and uncertainty separately, while `representative_support_certified_here` and `promotion_allowed` remain false. It can queue a bounded follow-up without claiming that the candidate is deployment-ready. [S5]

Cost accounting covers eight nonoverlapping phases, requires measured receipts or an explicit not-performed zero, and checks that phase charges sum to the outer CPU receipt. Attempt IDs cannot be charged twice. The scheduler can reuse completed evidence, resume an incomplete checkpoint, reassess cached outputs, block a missing dependency, or skip work when the remaining budget is insufficient. Its expected-gain fields are a future interface; they are not a working learned ranking policy. [S5]

## 3. Concrete gaps and improvement opportunities

### Calibrate the new endpoint, then evaluate the decision

The historical selector uses a fixed 0.5 threshold on main-result risk. That does not establish that the alternate is better whenever main risk is high. For coding, the relevant quantity is the expected difference in functional loss between incumbent and candidate, together with added cost and any regression constraints. A model can be uncertain about both candidates; a candidate can pass visible examples and still fail private cases.

Start with deterministic public checks and a frozen selection rule. If later fitting a selector, use separate development task families and explicitly define the target: for example, whether a repair improves functional correctness without breaking already satisfied requirements. Measure both calibration and end-to-end selection utility on untouched families. Compare against simpler controls such as no repair, blind retry, and selection using public tests alone. Do not transplant the tracking coefficients, feature normalization, or threshold as a coding-confidence model.

The three leave-one-family-out model rows in the archive are evaluation artifacts assigned externally. The optional DEV6 fit has no held-out utility result in the archive. Its presence cannot establish a deployable coding or tracking model. [S1, S7]

### Bind model bytes at the loading boundary

The standalone selector loader validates row size, schema, identity, finite coefficients, and normalization values. It does not take an expected content digest. The provider entry point parses the model and then opens the file again to record its hash. If the file changes between those reads, the logged digest need not describe the coefficients already parsed. This is a source-derived race possibility, not an observed historical failure. The archived experiment also used an external custody harness. [S2, S8]

A reusable loader should read one bounded byte buffer, hash that buffer, compare an externally supplied expected digest, and parse the same buffer. The candidate, runtime, and experiment records should carry that verified identity. Apply the same rule to model adapters, prompts, retrieval packs, and test contracts.

### Make trust boundaries explicit

The prospective API states that support/independence declarations are caller supplied and not certified by the API. The separate raw-risk diagnostic likewise says digest fields identify evidence but do not authenticate original packets. The distinction is deliberate and useful. A future LLM must not be allowed to manufacture an authoritative `tests_passed`, `independence_qualified`, or `contract_frozen` flag in its own response. Those fields should be produced by the execution harness and verified against retained content. [S5, S9]

### Package the qualified target independently

The archive’s README warns that top-level CMake references missing optional sources and an absent Eigen package configuration. It provides a historical direct compiler roster for the narrower selector/rollback target, but that relocated recipe has not been build-qualified here. A practical maintenance improvement is a self-contained build target for that closure, a dependency manifest, and CI that executes the selector contract tests. Keep historical experiment receipts distinct from receipts for a new machine. [S1]

## 4. Bounded integration and evaluation plan

1. **Define immutable artifacts.** A task contract identifies the required function or repository change, allowed inputs, side effects, and public checks. Each generated candidate receives a content hash. Execution receipts bind candidate, runtime, command, public check set, exit status, and outputs.
2. **Preserve a direct baseline.** The first model answer remains available throughout repair. Failure to parse, execute, or validate a repair yields a recorded refusal to replace it. The final output references the selected executable artifact.
3. **Try one diagnostic repair.** Use only public examples, compiler/runtime errors, and contract checks in feedback. Fix the number of attempts and generation budget before running. Keep hidden assessment inaccessible to generation, retrieval, and selection.
4. **Use fresh task families.** Compare direct generation, an equal-budget direct/retry control, and the guarded workflow. Rotate or balance condition order, and report loading costs consistently. Any examples or prompts tuned on the earlier eight-task pilot belong to development context.
5. **Score every scheduled task.** Report complete functional pass rate, format/contract failures, regressions from initially correct drafts, partial assertion results as a secondary diagnostic, calls, tokens, wall time, and failures. Keep all attempts, including unsuccessful repairs. A small pilot supports only a scoped conclusion about those tasks.
6. **Add learned selection only after data exists.** Define a train/development/final split by task family, freeze feature extraction and candidate generation, and evaluate probability quality and decision value separately. Repeated tests or model critiques require an explicit dependence analysis; they are not additional independent trials.

No part of this plan requires updating Qwen’s weights. The immediate hypothesis is that external evidence and artifact preservation can make a fixed model’s workflow more reliable. Whether it does so remains an empirical question for the separately recorded coding experiments.

## Source index

All paths below are relative to the top directory of the linked, SHA-256-pinned archive. Line references identify the inspected snapshot; the archive contains the full files and its internal checksum manifest.

| Reference | Primary source and relevant lines |
|---|---|
| S1 | `README.md` 9–23, 46–91, 123–155; `SOURCE_CUSTODY.json` 2–9; archive bytes and `SHA256SUMS` verified during this review |
| S2 | `source/include/probabilistic_tracker/actions/native_fallback_v1.hpp` 10–19, 51–60; `source/src/actions/native_fallback_v1.cpp` 28–120 |
| S3 | `source/tests/learning/native_fallback_policy_contracts.cpp` 80–114, 123–150 |
| S4 | `source/include/probabilistic_tracker/learning/native_policy_journal.hpp` 20–47, 57–72, 75–124 |
| S5 | `source/include/probabilistic_tracker/learning/prospective_policy.hpp` 13–44, 47–98, 100–139; `source/src/learning/prospective_policy.cpp` 35–85, 97–205, 209–317 |
| S6 | `source/src/learning/validation_sink.cpp` 192–269, 273–290; `source/include/probabilistic_tracker/learning/validation_sink.hpp` 6–8, 43–49 |
| S7 | `historical_runner/CONFIGURATION.json` 7–29, 30–50; `README.md` 123–138 |
| S8 | `source/src/development/fresh_main_provider_stream.cpp` 129–139; loader implementation in S2, 35–65 |
| S9 | `source/include/probabilistic_tracker/diagnostics/raw_risk_diagnostic.hpp` 7–24, 41–61; `source/src/diagnostics/raw_risk/diagnostic_core.cpp` 21–65. This is a separate retained diagnostic module, not the selector’s two-feature model. |

Selected source fingerprints for independent comparison:

```text
native_fallback_v1.cpp       e7c1203a37f9cd5be4398ae7ac4f9c1739a6e14d4e16b3b44969843713829531
native_policy_journal.hpp    2de5cbbabf10619555bdbfa945bacbcfd320a8ff9a847b8e1c7da437acc60146
prospective_policy.cpp      8ce978e3b664edc814f56d34c711b2869415900821b5d26bd0a1fe74aa2b234a
validation_sink.cpp         3333cec108320a01a4d124b0a58350890026ffd59774600168bb18457200709c
CONFIGURATION.json          e9a489ef16dc41c743acf6025783666e1e68437bb8b1b90389c60be5c6f5f13e
```

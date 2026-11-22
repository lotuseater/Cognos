# Expanded matched-model coding experiment — November 2026

## Purpose and status

This experiment compares Qwen2.5-Coder-1.5B-Instruct and Qwen2.5-Coder-7B-Instruct, both in official Q4_K_M GGUF form, on the same sixteen newly authored Python function tasks. It separates a model-size comparison from the incremental effect of one bounded repair. The tasks use familiar algorithm families; newly authored fixtures are not a claim that the algorithms are absent from model training data.

The model artifacts are pinned to the official [1.5B repository revision](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/tree/f86cb2c1fa58255f8052cc32aeede1b7482d4361) and [7B repository revision](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a). Downloaded files were checked against the upstream artifact hashes; the exact hashes are recorded below and in each run's manifest.

The fixture and protocol were frozen before either model generated an answer for this suite. **Both original runs are complete: 1.5B passes 3/16 complete tasks and 7B passes 12/16, under all four policies.** Actual public feedback improves three assertion groups in one 1.5B task without producing another complete pass. Every 7B initial answer passes its public checks, so the conditional policies perform **zero repairs**. Their equal 7B outcomes do not estimate a feedback-treatment effect. No task, test, prompt template, or selection rule is adjusted from observed model answers.

The separately prepared expanded repository-navigation fixture is not part of this function experiment. The user's subsequent emphasis on actual Codex solver performance with Graphify and Serena is handled by a separate repository trial.

## Measured 1.5B baseline

| Policy | Complete tasks | Public groups | Hidden groups | Policy calls | Generation-only seconds |
|---|---:|---:|---:|---:|---:|
| Initial answer, ceiling 512 | 3/16 | 27/48 | 51/112 | 16 | 99.755 |
| Generic self-review, at most 512 + 512 | 3/16 | 27/48 | 51/112 | 26 | 176.085 |
| Actual public feedback, at most 512 + 512 | 3/16 | 29/48 | 52/112 | 26 | 180.573 |
| Larger single call, ceiling 1024 | 3/16 | 27/48 | 51/112 | 16 | 99.479 |

The complete passes are `balanced_brackets`, `spiral_read`, and `merge_ranked`. Both repair policies attempt ten repairs and produce zero additional complete passes. Physical execution makes **52 model calls**, taking 356.382 seconds of generation and 369.318 seconds from the post-manifest experiment start through grading. There are no generation failures or generation timeouts. A defective `column_encode` implementation exceeds the bounded test-process time limit on the large-integer hidden case; this remains a failed check, not a dropped task.

Actual feedback makes a specific partial repair: the initial `search_range` function calls `bisect_left` and `bisect_right` without importing them. Its public diagnostics report `NameError`. The feedback repair adds the imports, raising that task from 0/10 to 3/10 groups, but keeps an inclusive upper bound where the contract requires an exclusive bound. Generic self-review does not add the import. Overall group counts are therefore 81/160 with actual feedback versus 78/160 for the other policies. This is partial progress, not an extra complete-task success.

Three initial candidates pass every public example while failing hidden requirements, so neither conditional policy repairs them:

- `decimal_add` converts whole strings with `int`, which fails on the stated 5,000-digit hidden inputs under the unchanged Python conversion limit.
- `next_permutation` computes the successor by mutating its input, violating the explicit nonmutation requirement.
- `column_encode` repeats one computed letter instead of performing bijective positional conversion. Its three public examples happen to pass; larger values reveal the incorrect algorithm and eventually trigger the test time limit.

Sixteen of the twenty repair programs have the same parsed Python syntax tree as their initial candidate. Of the four changed programs, only the feedback `search_range` repair changes any recorded check outcome. All sixteen larger-ceiling responses are byte-identical to their initial-512 counterparts. The fixture, entry point, shared controller, grading helper, and executable hashes all remain unchanged throughout the run. No recorded output is transformed or rescored afterward.

## Measured 7B result

| Policy | Complete tasks | Public groups | Hidden groups | Policy calls | Generation-only seconds |
|---|---:|---:|---:|---:|---:|
| Initial answer, ceiling 512 | 12/16 | 48/48 | 106/112 | 16 | 345.733 |
| Generic self-review, at most 512 + 512 | 12/16 | 48/48 | 106/112 | 16 | 345.733 |
| Actual public feedback, at most 512 + 512 | 12/16 | 48/48 | 106/112 | 16 | 345.733 |
| Larger single call, ceiling 1024 | 12/16 | 48/48 | 106/112 | 16 | 361.987 |

The first three rows select the same sixteen initial candidates. All sixteen
pass the three public groups, so neither conditional branch invokes the model
again. The rows are not three independent replications. Physical execution
therefore comprises **32 calls**, 707.719 seconds of generation and 712.284
seconds from the post-manifest experiment start through grading. There are no
generation failures or timeouts. All sixteen independent 1024-ceiling answers
are byte-identical to their 512-ceiling counterpart.

The four unsuccessful functions fail six hidden groups. The following diagnoses
come from the saved candidate text and original checker errors; candidates were
not rewritten or executed again for this analysis.

| Function | Failed hidden groups | Observed implementation defect |
|---|---|---|
| `evaluate_postfix` | `large_exact_division` | `int(left / right)` uses floating-point division, losing precision for the contract's large integers. |
| `decimal_add` | `long_carry_without_global_changes`, `long_independent_columns` | Whole-string `int` conversion encounters Python's unchanged 4,300-digit limit on 5,000-digit inputs. |
| `spiral_read` | `nested_input_unchanged` | Repeated `pop` calls change the caller's outer matrix and nested rows. |
| `wildcard_match` | `regex_punctuation_is_literal`, `newline_and_unicode` | Regex punctuation is not escaped, and the default regex dot does not match newline. |

Each defect violates an explicit contract clause. Passing the public examples
was insufficient to establish correctness, and the frozen gate intentionally
does not use hidden failures to request another generation. These results
support improving the breadth of executable development checks in a future
experiment; they do not measure the benefit of a hypothetical repair that was
never attempted here.

### Matched model comparison

On these exact tasks, the complete-task rate rises from **18.75% to 75%**, a net
nine tasks or 56.25 percentage points. Seven billion parameters do not dominate
every paired case: 7B gains ten tasks that 1.5B misses but loses `spiral_read`,
which 1.5B solves without mutation. The two common passes are `balanced_brackets`
and `merge_ranked`. This is a comparison of the two pinned quantized checkpoints;
it does not isolate parameter count from all training/checkpoint differences.

The independent post-run audit verifies 32 byte-identical initial/control prompt
files between models, equal fixture/controller/helper/executable and original
CLI-wrapper hashes, and the recorded model hashes. It recomputes all policy
totals from the saved selected-attempt check booleans, verifies all 1,285 original
artifact-inventory entries, and confirms all sixteen initial/control answer
pairs per model are byte-identical. All **265 audit checks** pass. The new
`cognos-expanded-feedback-7b/postrun_analysis.json` records this arithmetic and
the static diagnoses without changing either run's outputs or grades.

For the shared initial policy, observed generation time is about 3.47 times as
large for 7B on this host. Physical whole-experiment totals have a different
ratio because 1.5B makes twenty extra repair calls. Startup, OS caches and shared
host conditions are part of the measurements; timing is not a controlled
hardware-efficiency claim.

## Instrumented repeats: exact tokens, time and memory

After the original studies finished, the user requested richer usage
measurements and authorized repeats where counters were missing. Both models
were rerun serially on the identical frozen sixteen-task fixture, controller,
grading helper, Cognos executable and model bytes. The new runs are
`cognos-expanded-feedback-metrics-1p5b` and
`cognos-expanded-feedback-metrics-7b`. **All 84 repeat-suite calls have complete
counter receipts.** All 84 prompt files and API-answer files are byte-identical
to their corresponding original files, and every saved check's pass/fail outcome
is unchanged. Check files contain new timings and are not themselves
byte-identical. These are instrumentation repeats on the same tasks, not new
independent task samples.

### Policy cost and quality in the repeats

| Model | Policy | Complete tasks | Charged calls | Prompt tokens evaluated | Generated tokens, including stop | Complete-call seconds |
|---|---|---:|---:|---:|---:|---:|
| 1.5B | Initial 512 | 3/16 | 16 | 3,908 | 1,984 | 102.131 |
| 1.5B | Generic self-review | 3/16 | 26 | 8,209 | 3,268 | 180.876 |
| 1.5B | Actual public feedback | 3/16 | 26 | 8,409 | 3,296 | 183.093 |
| 1.5B | Direct 1024 | 3/16 | 16 | 3,908 | 1,984 | 102.335 |
| 7B | Initial 512 | 12/16 | 16 | 3,908 | 1,456 | 356.558 |
| 7B | Generic self-review | 12/16 | 16 | 3,908 | 1,456 | 356.558 |
| 7B | Actual public feedback | 12/16 | 16 | 3,908 | 1,456 | 356.558 |
| 7B | Direct 1024 | 12/16 | 16 | 3,908 | 1,456 | 354.738 |

Policy totals charge the shared initial call to each policy. The physical totals
below count each executed call once. The 7B conditional policies again make zero
repairs, so their three identical rows describe the same selected initial calls.
The repeat preserves the original assertion totals: 1.5B has 27/48 public and
51/112 hidden groups, with actual feedback reaching 29/48 and 52/112; 7B has
48/48 public and 106/112 hidden groups under every policy.

| Physical repeat | Calls | Prompt tokens | Generated tokens | Complete-call seconds | User + system CPU seconds | Peak model-process RSS |
|---|---:|---:|---:|---:|---:|---:|
| 1.5B | 52 | 16,618 | 6,564 | 364.174 | 1,216.971 | 1.864 GiB |
| 7B | 32 | 7,816 | 2,912 | 711.296 | 2,303.480 | 7.214 GiB |

The instrumented initial 7B policy generates fewer tokens while solving more
tasks, but takes about 3.49 times as long as the 1.5B initial policy. Token count
alone is therefore an incomplete compute or speed measure across these model
sizes. The largest generation is 335 tokens for 1.5B and 218 for 7B; **none of
the 84 calls reaches its declared output ceiling**. In these runs, doubling the
single-call ceiling changes neither output bytes nor actual generated count.

### How the counters were obtained

The [measurement wrapper](../../tools/qwen_metrics_cli.py) invokes the unchanged
llama.cpp b12359 CLI with the original seed 42, four inference/batch threads,
zero GPU layers, and all semantic runtime arguments. It removes `--log-disable`
and adds `--perf --verbosity 3 --log-file`; `--no-show-timings` remains set. This
changes observation and profiling overhead rather than the model input or
sampling settings. A paired tiny runtime probe verified identical API answers
before the repeat wrapper was frozen. The wrapper SHA-256 is
`3f2190a5a8eb898b0deccd2f4acebf8bfb29cea405a3aafe293b61ec59f0c16a`.

The pinned
[server timing implementation](https://github.com/ggml-org/llama.cpp/blob/b12359/tools/server/server-context.cpp)
prints integer `stats.n_prompt_processed` and `stats.n_gen` counters. Those
integers are parsed directly, with a one-completion check and an independent
integer-total check. Counts are not reconstructed from rounded token rates or
estimated by retokenizing output text. An empty initial slot is observed for
every call. Prompt counts include the system message and chat-template tokens
actually evaluated. Generated counts include sampled terminal/special tokens;
they exclude CLI banners and prompt echo and are not simply the length of the
visible Python code. The wrapper does not expose an API billing counter or a
finish reason.

Every call retains the exact pre-parser prompt/system files, executed arguments,
raw stdout, raw stderr, complete CLI log, source hashes, start/end timestamps,
CPU usage and memory evidence. The CLI may still strip a final newline and apply
its chat template, as in the original run. Raw stdout is replayed without
content changes after the child exits, so these measurements do not describe
time to first token or streaming latency.

The complete-call interval comes from the unchanged controller and includes
process/model startup and cleanup. CPU time comes from POSIX `wait4` and sums
work across threads, so it can exceed elapsed time. RSS uses Linux's child-process
high-water mark, converted from KiB to GiB. The pinned CLI hosts its server in a
thread; this figure includes the model process and excludes the outer Cognos and
Python controller. Separate 50 ms process-tree samples are retained but may miss
brief peaks. The shared host was not isolated from other verification work.

The [read-only aggregation tool](../../tools/summarize_qwen_metrics.py) binds each
CLI receipt to the attempt label, validates the prompt and artifact hashes,
checks the logging-only argument transformation, and joins measurements to the
unchanged saved grades. Each repeat's new `metrics_summary.json` contains both
physical and policy accounting, per-call measurements, and comparisons with the
original run. An independent raw-log tally reproduced the token sums. Original
`report.json` files retain their unavailable API-usage fields; exact observations
belong to these repeats and are not retroactively assigned to earlier calls.
Short instrumentation probes are separate from the 84-call suite tables.

## Frozen comparison

| Policy | Generation | Selection |
|---|---|---|
| Initial answer | One call, output ceiling 512 | Retain the initial candidate |
| Generic self-review | Shared initial; one repair with ceiling 512 if public checks fail | Retain initial on public pass; otherwise retain the single repair |
| Actual public feedback | Same shared initial and gate; one repair with ceiling 512 | Same selection rule, with compact actual public diagnostics |
| Larger single-call control | One independent call, output ceiling 1024 | Retain that candidate |

Both repair prompts contain the same contract, public examples, and current candidate in a Python code fence. Only the feedback section differs. Generic self-review knows that public checks failed, but receives no individual outcomes. Actual feedback contains at most three failing public-check messages, in fixture order, each capped at 160 characters; ordinary value mismatches include expected and observed values. A failed repair is not replaced by a more favorable candidate after checking. Hidden outcomes never trigger or select a repair.

The physical initial call is shared. Policy call/time totals charge it to each policy, while physical totals count it once. Better initial answers can cause one model to make fewer repair calls than another under the same conditional policy. Within each model, the two repair policies use identical initial candidates and identical repair gates.

All calls use the real Cognos `LlamaCppRuntime`, temperature 0, seed 42, context 4096, four inference threads, four batch threads, zero GPU layers, and the pinned llama.cpp b12359 CLI. `--no-escape` disables escape reinterpretation. Each generation has a fresh process and temporary Cognos storage root, with no adapter or retrieval corpus. Generation timeout is 180 seconds; test timeout is three seconds. Calls are serial across models. API messages and answers are preserved; they describe the API boundary, not every downstream chat-template or CLI transformation.

## Task coverage and preflight

Each task has three public and seven hidden groups: **48 public and 112 hidden groups** per model policy. A complete task passes only when every public and hidden group passes and generation succeeds. Assertion-group totals are secondary descriptive results; the groups contain different numbers and kinds of assertions.

| Function | Family | An important hidden requirement |
|---|---|---|
| `balanced_brackets` | Nested delimiter validation | Quoted brackets still count; bracket types must nest |
| `longest_unique_slice` | Sliding window | Earliest tie and an old duplicate outside the active window |
| `minimum_coin_count` | Unbounded dynamic programming | Non-greedy optimum and repeated denominations |
| `knight_distance` | Graph breadth-first search | Board boundaries, blocked landings, and all move orientations |
| `dependency_layers` | Directed graph layering | Whole ready waves, duplicate prerequisites, and residual cycles |
| `evaluate_postfix` | Exact stack evaluation | Operand order and large signed division toward zero |
| `decimal_add` | Long decimal arithmetic | 5,000-digit inputs without changing conversion settings |
| `next_permutation` | Combinatorial successor | Duplicate values and resetting the descending suffix |
| `spiral_read` | Matrix boundary traversal | Single dimensions and nested layers without duplication |
| `search_range` | Ordered boundary search | Exclusive upper bound and missing values at both extremes |
| `fraction_sum` | Exact rational arithmetic | Sign normalization, reduction, and large cancellation |
| `wildcard_match` | Pattern dynamic programming | Literal regex punctuation, newline, and Unicode characters |
| `merge_ranked` | Multiway merging | Equal-value provenance order and empty-row indices |
| `column_encode` | Bijective positional encoding | Repeated carries and unrestricted integer size |
| `tree_path_sums` | Tree aggregation | Single-child nodes and duplicate path sums |
| `one_edit_apart` | Edit-distance decision | Exactly one edit and no transposition operation |

Every reference passed all of its checks, and an independent reviewer repeated all 160 groups in fresh namespaces. All sixteen purposeful, syntactically valid semantic mutants were rejected. Five required hidden checks to expose their defect: incomplete knight moves, whole-integer conversion on long decimals, an unchanged permutation suffix, regex-style dot matching, and incorrect merge tie ordering.

Exact tokenization with both installed Qwen2.5 model tokenizers gives **53–190 tokens** for each complete reference solution including its Python code fence. Thus a compact correct solution exists comfortably within the 512-token output ceiling for every task. These are reference-text token counts, not measurements of model-generated token usage.

The fixture and each hidden group include requirement annotations. The model receives the contract, public examples, and output instruction only; reference source, hidden test code, and requirement annotations are not included in prompts. Candidate hidden grading begins only after all generation and selection for that model run have finished.

## Reproduction and provenance

```sh
python tools/expanded_feedback_benchmark.py --validate-fixtures
python tools/expanded_feedback_benchmark.py \
  --binary /absolute/build-cognos/cognos_coding_benchmark \
  --model /absolute/model.gguf \
  --llama-cli /absolute/cognos-benchmark-cli.sh \
  --output /absolute/new-model-results
```

The new entry point reuses the corrected controller and grading implementation. Backward-compatible configuration selects sixteen tasks, fixes candidate framing to a Python fence, and records separate entry-point and shared-controller snapshots/hashes. The original eight-task command retains its defaults and still passes its reference validation; prior raw results and archived snapshots were not changed.

To collect the additional Linux CLI measurements, use a new output directory and
provide the real pinned executable separately from the recording wrapper:

```sh
COGNOS_QWEN_REAL_CLI=/absolute/llama-cli \
COGNOS_QWEN_METRICS_ROOT=/absolute/new-results/cli_metrics \
python tools/expanded_feedback_benchmark.py \
  --binary /absolute/build-cognos/cognos_coding_benchmark \
  --model /absolute/model.gguf \
  --llama-cli /absolute/Cognos/tools/qwen_metrics_cli.py \
  --output /absolute/new-results
```

The retained `metrics_protocol.json` identifies the frozen wrapper and real CLI
hashes used by the repeat. With that protocol file and the per-call records in
place, `python tools/summarize_qwen_metrics.py --run /absolute/new-results
--original /absolute/original-results` writes a separate metrics summary without
executing the model or candidates. The original trial orchestration preserved
this protocol before either instrumented model run; a new reproduction should
likewise freeze its wrapper and input hashes before inference.

The pre-inference freeze was recorded at `2026-11-22T18:33:10.898028+00:00` in `cognos-expanded-feedback-preflight/protocol_frozen.json`.

| Input | SHA-256 |
|---|---|
| Expanded fixture | `3a4241bc0f48ca88fb1ca601e765ab6a841f00d9c2288f29d21e1edd39d92308` |
| Expanded entry point | `9434dbf5a6246d82b9fa6a92208c4106179cd893c32137d143702cfbe876ef52` |
| Shared controller | `9de9d3e86b09b7c2b64cf68481abe4ebc3d943e0d7e3f05ddbf7a7b1489f9ddc` |
| Grading helper | `ef23e23edb3f25cd9b6aaf2d6aaf8c2fe496fe441c578ddf605f1d31f0e73f42` |
| Cognos executable | `ffbc2934a90b59da582a2b714247086923a578edb16eaca822ec0c0b4c550804` |
| Qwen 1.5B GGUF | `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046` |
| Qwen 7B GGUF | `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c` |

Model results are stored separately as `cognos-expanded-feedback-1p5b` and `cognos-expanded-feedback-7b`. Each run saves its frozen fixture, entry point, controller, grading helper, model/CLI hashes, every prompt and runtime answer, call journals, extracted code, checks, selections before hidden grading, timings, and artifact hash inventory.

## Interpretation boundaries

Sixteen custom functions improve breadth over the earlier eight-task pilot but do not establish a representative benchmark estimate. Results from these different tasks should not be compared with the earlier suite as though only one condition changed. The comparison of interest is between models and policies on this same frozen suite.

Output ceilings do not establish equal actual tokens or compute. The original
runtime API does not expose generated-token usage or a finish reason; the
instrumented repeats add exact CLI token counters separately, while finish
reason remains unavailable. Complete-call timings include model/process startup
and exclude checker/controller work outside that call. OS caches are not
explicitly reset. Test subprocesses have time and resource limits, but are not
hostile-code security sandboxes. No training or 27B inference occurs in this
experiment.

## Resource use per complete task

For the same 16-task initial-answer policy, dividing the entire policy cost by
complete tasks gives **1,964 input-plus-generated tokens per complete task for
1.5B**, versus **447 for 7B**. The analogous complete-call time ratios are
34.044 versus 29.713 seconds per complete task. These denominators charge failed
tasks to the policy: they are not the mean latency of successful tasks. The
larger model took longer across the entire workload but completed four times as
many tasks in this small suite.

The calculation is retained in
`docs/evals/codex_qwen_expansion_2026_11/qwen_derived_efficiency.json`, with exact
input metric hashes and every policy row. It is arithmetic on existing results,
with no new inference or rescoring. One deterministic sample per task supports
this observed tradeoff, not a stable efficiency forecast. The Codex study uses
different tasks and lacks native usage, so its tool-text counts cannot be used
as a comparable cross-model cost denominator.

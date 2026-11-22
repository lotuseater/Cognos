# Repository-inspired bounded feedback experiment — November 2026

## Question and result

Can one bounded repair informed by real execution failures help a small local coding model more than a generic request to review the same code? This experiment uses eight fresh Python function tasks, one shared initial response per task, and final checks that never enter a generation prompt or candidate-selection decision.

The frozen first run found **no improvement in complete-task correctness**: every policy passed 2 of 8 tasks. Both repair policies attempted six repairs and fixed none; they also lost partial correctness because all twelve repair responses copied the input delimiter identifiers into executable output. The run additionally exposed a real prompt-transport defect involving literal backslashes. These results describe the recorded workflow, and do not establish that correctly delivered execution feedback is ineffective.

A separately labeled diagnostic rerun on the **same eight tasks**, after correcting candidate framing and escape processing, also passed 2/8 in every policy. It removed the delimiter failures, but ten of twelve repairs simply reproduced the initial program structure and the other two introduced a hidden-check regression. The tested model, prompt, and one-repair policy therefore showed no coding-quality gain, including after those interface corrections.

Protocol and task fixtures were written and reference-checked before the first model call. The fixture, runner, grading helper, and executable hashes were unchanged throughout the run. No answer was repaired by the evaluator, no marker was stripped after the fact, and no model generation was repeated for these first-run scores.

The repository includes a durable [experiment summary](../evals/local_qwen_transfer_2026_11/summary.json) and [complete evidence archive](../evals/local_qwen_transfer_2026_11/results.zip). The archive preserves both feedback runs alongside the separate repository-navigation experiment and transport verification; the first-run and diagnostic files retain their distinct manifests and snapshots.

## First-run results

| Policy | Complete tasks | Public groups | Hidden groups | Policy calls | Generation-only seconds |
|---|---:|---:|---:|---:|---:|
| Initial only, ceiling 512 | 2/8 | 14/24 | 39/56 | 8 | 39.087 |
| Generic self-review, at most 512 + 512 | 2/8 | 6/24 | 14/56 | 14 | 76.275 |
| Actual execution feedback, at most 512 + 512 | 2/8 | 6/24 | 14/56 | 14 | 78.747 |
| Larger single call, ceiling 1024 | 2/8 | 14/24 | 39/56 | 8 | 41.643 |

“Generic self-review” is a coarse-feedback control: it knows that the public checks failed, but receives no individual failure details. Policy totals charge the shared initial generation to each policy. Physical execution comprised **28 model calls**, 157.578 seconds of generation, and 161.441 seconds from the post-manifest experiment start through grading. Generation-only times include process/model startup and exclude test execution and controller work. There were no generation timeouts or runtime failures.

The successful functions were `nearest_greater_distance` and `flatten_levels`, which passed all ten groups in both single-call arms. Both repair policies retained these initial answers without another call. That protection follows from the gate; zero complete-task regressions is not independent evidence of reliable repair. No initial answer passed all public groups while failing hidden groups in this particular sample.

For each repair policy, **0 of 6 attempted repairs** became fully correct, and all six lost previously passing hidden groups: hidden correctness fell from 39/56 to 14/56. Including public groups, scores fell from 53/80 to 20/80. The independent 512- and 1024-ceiling responses were byte-for-byte identical for all eight tasks. Increasing that ceiling alone changed neither the output nor its correctness here.

| Task | Initial / larger-call groups passed | Each repair policy's final groups | Observed initial failure |
|---|---:|---:|---|
| `split_escaped` | 6/10 | 0/10 | Drops empty fields and final backslashes |
| `nearest_greater_distance` | 10/10 | 10/10, retained | None in the frozen checks |
| `keep_last` | 4/10 | 0/10 | Keeps first occurrences instead of last |
| `normalize_parts` | 5/10 | 0/10 | Drops leading parent components and retains dot components |
| `earliest_sum_pair` | 6/10 | 0/10 | Sorts the input in place and returns indices in the sorted list |
| `flatten_levels` | 10/10 | 10/10, retained | None in the frozen checks |
| `apply_splices` | 6/10 | 0/10 | Applies original coordinates to an already modified string |
| `transpose_ragged` | 6/10 | 0/10 | Appends padding at column ends and rejects a leading empty row |

### Failure mechanisms observed in the saved answers

All twelve repair responses reproduced `BEGIN_CURRENT_CANDIDATE` and `END_CURRENT_CANDIDATE`, which the prompt used to delimit input. Eleven parse as Python but fail with `NameError` before the function is called. The execution-feedback `split_escaped` answer also contains an unterminated string literal. The model did change function bodies in some responses, such as adding an incorrect branch to the generic `keep_last` repair, so the returned delimiters are not just an unremoved CLI prompt echo. The strict evaluator correctly retained these failures instead of silently deleting output text.

The backslash problem has an independent source-level cause. At the pinned llama.cpp revision, [common parameters default escape processing to true](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/common.h), [argument processing transforms the loaded prompt](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/arg.cpp), and [the transformation collapses escaped backslashes and interprets escape sequences](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/common.cpp). Cognos's first-run invocation did not include `--no-escape`. Consequently, a Python candidate saved verbatim at the API boundary was not necessarily delivered verbatim to the model. The `split_escaped` repair prompt contains a two-backslash Python literal that this parser changes to one backslash. This affects both repair arms and limits algorithm-level interpretation of that task.

The practical next change is to disable escape-sequence reinterpretation at the CLI boundary, use a proper Python fence to present a candidate, and keep executable artifacts separate from narrative output. Any rerun after those changes is a **post-discovery diagnostic on the same eight tasks**, not fresh held-out validation. The original results and snapshots remain intact.

## What was borrowed from repository review

The inspected Pi fork routes structured tool results and failures back through its agent loop and rejects executing tool calls from a truncated model response. Those are useful patterns for an explicit check–repair loop; this experiment tests the narrower hypothesis that compact, actual check failures help a small model repair code. It does not run Pi itself. Sources: [agent loop at the inspected Pi branch](https://github.com/lotuseater/pi/blob/d337dea022be403f8346e82a6718041e584acd79/packages/agent/src/agent-loop.ts) and [bounded shell execution](https://github.com/lotuseater/pi/blob/d337dea022be403f8346e82a6718041e584acd79/packages/coding-agent/src/core/tools/bash.ts).

The inspected Codex fork maintains explicit task memory across context pressure and has a separate self-review mechanism. Here the contract and current candidate are carried verbatim into a single repair, and generic self-review is the comparison arm. This is a small controller written for the experiment, not a claim that the Codex fork was ported or benchmarked. Sources: [task memory](https://github.com/lotuseater/codex/blob/f000afaffe781ef39e596e85786a94c966d9d964/codex-rs/task-memory/src/lib.rs) and [self-review](https://github.com/lotuseater/codex/blob/f000afaffe781ef39e596e85786a94c966d9d964/codex-rs/self-review/src/lib.rs).

## Frozen design

The model is the official Qwen2.5-Coder-1.5B-Instruct Q4_K_M GGUF, served locally by llama.cpp b12359 through Cognos's real `LlamaCppRuntime` and the existing C++ benchmark driver. It uses temperature 0, seed 42, context 4096, four generation threads, four batch threads, and zero GPU layers. Calls run serially, each in a fresh process and temporary Cognos storage root. No adapters, corpus memory, remote inference, or paid compute are used.

| Policy | Initial generation | Further generation | Selection rule |
|---|---:|---:|---|
| Initial only | 512-token ceiling | None | Keep initial candidate |
| Generic self-review | Same shared initial | At most one 512-token repair | Repair only if initial public checks fail; otherwise keep initial |
| Execution feedback | Same shared initial | At most one 512-token repair | Same gate; provide actual public diagnostics |
| Larger single call | Independent 1024-token ceiling | None | Keep that single candidate |

Both repair prompts contain exactly the same task contract and current candidate. The feedback section is the only difference. The generic arm is told that public checks failed and asked to review the contract, examples, boundaries, and mutation requirements. The execution-feedback arm receives at most the first three failing public diagnostics, in fixture order, each truncated to 160 characters. If repair is triggered, its answer is retained even if public checks still fail; there is no best-of selection or second repair.

Public examples are included in every task contract, including both single-call controls. The hidden tests and reference solutions are never supplied to the model. All generation and candidate selection finish before hidden candidate grading begins. Reference solutions are checked against both test sets before inference, which validates the fixture without exposing candidate outcomes.

The initial response is physically generated once and shared by the two repair policies. Policy call and time totals charge that initial call to each policy; physical experiment totals count it once. The 1024-token control matches the maximum *declared output ceiling* of a two-call policy. It does not establish equal actual token usage, input tokens, runtime, or compute. The runtime provides neither generated-token usage nor a finish reason. Two public-passing tasks needed only 512 declared tokens under either conditional policy, while each of the six repaired tasks had a combined ceiling of 1024.

## Tasks and correctness checks

These eight contracts do not reuse the earlier pilot's eight functions. There are three public groups and seven hidden groups per task: 24 public and 56 hidden groups in total. Independent review checked reference execution and clarified simultaneous-edit interval ordering before the fixture was frozen.

| Function | Main requirement | Representative hidden boundary |
|---|---|---|
| `split_escaped` | Split on unescaped commas, escaping exactly one following character | Trailing backslash and escaped backslash before a delimiter |
| `nearest_greater_distance` | Distance to the first strictly greater value on the right | Equal and negative values; input unchanged |
| `keep_last` | Retain last occurrences in their original positional order | Case sensitivity and fresh-list requirement |
| `normalize_parts` | Normalize relative path components without losing leading parents | Literal components and climbing above the starting point |
| `earliest_sum_pair` | Lexicographically earliest pair of distinct indices | Minimize first index before second index |
| `flatten_levels` | Flatten only the requested number of nested-list levels | Empty nested lists and zero-depth copying |
| `apply_splices` | Apply unordered edits using original string coordinates | Adjacent replacements, Unicode indices, and no list mutation |
| `transpose_ragged` | Produce padded, independent columns | Leading empty rows and independent output lists |

A task passes only when its selected candidate passes every public and hidden group and generation succeeded. Failed generations, malformed code, timeouts, and exceptions remain failures in the denominator. The original API response is saved unchanged. Code extraction accepts a bare function or one complete Python fence, using the existing deterministic extractor; it does not search for a preferred fragment, reformat code, add imports, or run a prose finalizer.

Each check batch runs in an isolated Python child with a three-second wall timeout, minimal environment, and POSIX limits of 384 MiB address space, one MiB file output, 32 descriptors, no core dump, and bounded CPU time. This is resource containment, not a security sandbox. Generation has a 180-second timeout and terminates its process group on timeout.

## Reproduction and evidence

```sh
python tools/repo_feedback_benchmark.py --validate-fixtures
python tools/repo_feedback_benchmark.py \
  --binary /absolute/build-cognos/cognos_coding_benchmark \
  --model /absolute/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf \
  --llama-cli /absolute/cognos-benchmark-cli.sh \
  --output /absolute/new-result-directory \
  --cli-description 'llama.cpp b12359; seed 42; CPU threads 4/4; GPU layers 0'
```

The wrapper used for this run invokes the verified b12359 `llama-cli` with `--seed 42 -t 4 -tb 4 -ngl 0` before forwarding the runtime arguments. The model artifact SHA-256 is `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`.

The first-run result directory is `/workspace/scratch/38482ff9089b/cognos-repo-feedback-results`. It includes `report.json`, the frozen fixture, runner and grading-helper snapshots, input hashes, all prompts, exact runtime answers, API call journals, extracted candidates, public and hidden outcomes, pre-hidden candidate selections, and a hash inventory. Reference validation passes all eight tasks and all 80 groups without model calls. `postrun_analysis.json` records the answer-hash comparisons and failure counts without performing any new generation or rescoring.

| Frozen input | SHA-256 |
|---|---|
| Fixture | `15088d2b9222fa21e6326dff2a64172fb8db3b5d3318b8ed60c4978d33f76903` |
| First-run runner | `e78840c702816fbe89498266177552ca611d336938f2e6986413ebdbeda6f08a` |
| Grading helper | `ef23e23edb3f25cd9b6aaf2d6aaf8c2fe496fe441c578ddf605f1d31f0e73f42` |
| First-run C++ executable | `bdf166bf5ba68a43243f83995945f746f04391cd6e6593096977307b31e4e3a3` |

The first-run fixture was frozen at `2026-11-22T17:48:16.427002+00:00`. The runtime source checkout was `ced2e5809fa733e66557055ce06e84de172f8df2`; the experiment files were new working-tree files. The dependency setup record and CLI wrapper are copied alongside the result, with additional hashes for the actual llama CLI and relevant runtime source files.

## Interpretation limits

Eight custom tasks and one deterministic setting are a pilot, not evidence of general benchmark leadership or a reliable population-level effect. These tasks, prompts, and ceilings differ from the earlier eight-task experiment, so pass-rate differences between the two suites are not a controlled estimate of improvement. A useful result here must be interpreted within the paired fresh-task comparison.

Diagnostics can reveal public expected values and failing inputs; that is the treatment being tested, while hidden checks remain unavailable. A public-pass gate can miss hidden failures and therefore decline to repair incorrect code. Extra output capacity can also improve a single-call response, which is why the 1024-token control is included. Startup and prompt-processing time affect latency, and feedback inputs are longer than generic-review inputs. Results from this 1.5B quantized model do not establish that the same change benefits a 27B Qwen model.

## Completed post-discovery diagnostic

A separate revision added `--candidate-envelope code-fence`, placing the unchanged current candidate inside a Python fence instead of bare identifier markers. Cognos now adds `--no-escape` to disable escape-sequence reinterpretation and preserve literal backslashes. All four policies were generated again with the corrected runtime, in a separate result directory. The fixture, public and hidden checks, output ceilings, feedback limits, selection gate, and scoring remained unchanged.

| Diagnostic policy | Complete tasks | Public groups | Hidden groups | Policy calls | Generation-only seconds |
|---|---:|---:|---:|---:|---:|
| Initial only, ceiling 512 | 2/8 | 14/24 | 39/56 | 8 | 42.339 |
| Generic self-review, at most 512 + 512 | 2/8 | 14/24 | 38/56 | 14 | 79.158 |
| Actual execution feedback, at most 512 + 512 | 2/8 | 14/24 | 38/56 | 14 | 81.152 |
| Larger single call, ceiling 1024 | 2/8 | 14/24 | 39/56 | 8 | 43.463 |

There were 28 physical model calls, taking 161.434 seconds of generation and 165.545 seconds from the post-manifest experiment start through grading. All generation calls succeeded, and no generation timed out. The fixture, runner, grading helper, and binary remained unchanged throughout the rerun. The two full passes were again retained without repairs; there were no initial public-passing/hidden-failing candidates.

All eight initial responses were byte-identical to the first run, and every 1024-ceiling control matched its corresponding initial answer. Neither repair policy fixed any of its six attempted tasks. Each passed 52/80 total groups, one fewer than the 53/80 initial score. Both lost the hidden `apply_splices` insertion-into-empty-string check by adding bounds guards against the already modified result; neither fixed the original-coordinate error. In ten of the twelve repair outputs, the parsed Python syntax tree was identical to the initial candidate. No repair output copied the original delimiter identifiers. These observations separate the repaired output interface from the remaining model failures without transforming or rescoring any code.

The transport fix was checked independently of model inference. Three probes containing Python, regular-expression, and JSON backslashes produced different token IDs under the pinned tokenizer's default file processing; with `--no-escape`, each probe's file token IDs matched its literal standard-input tokenization. The saved proof is `cognos-prompt-transport-verification.json` and records zero model-inference calls. A separate runtime test uses a recording CLI to verify UTF-8 prompt-file bytes before CLI parsing, the required flag, shell-safe argument passing, and temporary-file cleanup; its control failed against the old executable. These checks establish the flag and the observed escape behavior, not complete byte identity of actual model input: the pinned CLI also trims one final newline when loading a prompt file, and the tokenizer has its own file-loading path. API message logs remain the record of text supplied by Cognos before those downstream steps.

The revised runner was frozen before any diagnostic generation at SHA-256 `9274e9a15f3eab26fb403e09ce60f1f351973d7df111abea02cc02da483bb2f9`; the fixture remains `15088d2b9222fa21e6326dff2a64172fb8db3b5d3318b8ed60c4978d33f76903`. A zero-inference compatibility check reproduced all twelve original repair prompts exactly under the retained `markers` option and verified that the `code-fence` option preserves each current candidate's contents. Reference validation again passed all 80 groups.

The diagnostic invocation added `--candidate-envelope code-fence` to the command above and used `/workspace/scratch/38482ff9089b/cognos-repo-feedback-v2-results`. The default `markers` option is retained only to make the original protocol reproducible; it should not be interpreted as the preferred candidate interface. The diagnostic C++ executable SHA-256 is `ffbc2934a90b59da582a2b714247086923a578edb16eaca822ec0c0b4c550804`, and its manifest was frozen at `2026-11-22T18:03:04.975325+00:00`.

This revision is explicitly development after observing failures on the same tasks. It cannot supply a new held-out estimate, and it changes two interface conditions together: candidate framing and CLI escape processing. The inherited phrase “fresh tasks” in its manifest describes the fixture's original creation before the first run; it does not mean the diagnostic tasks were newly held out. The original and diagnostic runs are not 16 independent tasks. Neither provides evidence that the tested repair loop improves a 27B model.

The justified reusable pieces are explicit task contracts, bounded execution, saved raw evidence, literal-backslash transport, and artifact-format validation. Their reliability value should be distinguished from model-quality gain. For this Qwen 1.5B configuration, adding the tested repair call cost more generation time and did not improve complete correctness. A future attempt should be validated on newly frozen tasks after its interface and policy are settled, rather than continuing to tune against these eight cases.

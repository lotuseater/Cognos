# Small-Qwen coding experiment

**Date:** 22 November 2026. **Result:** no end-to-end coding benefit was measured
from Cognos in this eight-task CPU pilot. Direct Qwen passed **2/8** tasks after
an additional check of the original nonmutation requirement; Cognos passed
**0/8**, both before and after a command-routing repair discovered during the
experiment. The repaired Cognos path averaged **24.30 seconds/task**, versus
**6.32 seconds/task** directly.

This result concerns one small quantized model, short custom Python functions and
the specific orchestration/configuration below. It does not measure repository
engineering, persistent-memory benefit or Qwen 27B performance.

## Evidence and tools

- [Machine-readable summary](evals/qwen_coder_2026_11/summary.json)
- [Complete experiment records](evals/qwen_coder_2026_11/results.zip): manifests,
  frozen tasks, API prompts/responses, call journals, mission traces, candidate
  code, test diagnostics, original and supplementary scores, source fingerprints,
  runner snapshots, and regression-test logs
- [C++ runtime/orchestration harness](../tools/coding_benchmark.cpp)
- [Experiment driver](../tools/coding_benchmark.py)
- [Post-run contract audit](../tools/audit_coding_benchmark.py)
- [Original task fixture](../tests/fixtures/coding_tasks.json)
- [Supplementary nonmutation assertion](../tests/fixtures/coding_additional_checks.json)

The archive contains text and generated candidate code, not model weights or
compiled executables. `summary.json` records its SHA-256. Original experiment
results are retained alongside subsequent audits; no score was silently replaced.

## Model and environment

| Setting | Actual configuration |
|---|---|
| Model | Official `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF` (model card: 1.54B parameters) |
| Quantization | `Q4_K_M` |
| Model revision | `f86cb2c1fa58255f8052cc32aeede1b7482d4361` |
| Weight file | `qwen2.5-coder-1.5b-instruct-q4_k_m.gguf`, 1,117,320,768 bytes |
| Model SHA-256 | `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046` |
| Runtime | Official llama.cpp `b12359`, commit `b1b770d90d94cad9e9ea5b993bdbc383a522fb28` |
| Hardware | CPU only; 9 logical CPUs exposed, about 9.7 GiB RAM, no swap |
| CPU identity reported by host | AMD EPYC 9V74; this does not mean an entire 80-core processor was allocated |
| Threads | 4 generation threads, 4 prompt-processing threads |
| Sampling | Temperature 0, inference seed 42 |
| Context | 4,096 tokens |
| Reasoning | Existing runtime option `--reasoning off` |

The model and official 23,311,084-byte CPU runtime archive were checksum-verified.
The runtime archive SHA-256 is
`0bc1f091e8916102b6d8f2cf944233a620e90a0f856c72d0ce41150c65c2e72e`.
Model and runtime downloads used ordinary public HTTPS; no paid compute job was
started. The small coder checkpoint fit the available environment and avoided a
GPU requirement. No 27B checkpoint was executed or trained.

Sources: [pinned official model card](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/blob/f86cb2c1fa58255f8052cc32aeede1b7482d4361/README.md)
and [official runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b12359).

## Protocol

The original experiment used eight task specifications, each with eight assertion
groups, fixed before model evaluation. Reference implementations were checked
against all 64 groups. Independent review clarified two specifications before
the fixture was frozen; no generation had run at that point.

Each task was evaluated in three predeclared conditions:

| Condition | Implementation | Declared output ceiling |
|---|---|---:|
| Direct | One real `LocalModelRuntime::chat` call | 192 tokens |
| Cognos | Real `TeamOrchestrator::run_mission`, fresh knowledge base | Native role ceilings: 220 draft + 140 review + 192 final + 140 final review, when all four calls occur |
| Direct-budget | One real runtime call | 692 tokens |

Both direct conditions retain the same runtime's built-in Cognos system prefix,
model transport and cleanup. They bypass orchestration. The Cognos condition
sets all calls to temperature zero for comparison; native production sampling
normally uses different low temperatures for the roles. Its role prompts,
budgets and control flow were otherwise preserved.

The 692-token control matches a nominal four-call sum of output ceilings. It is
**not measured token or compute parity**. Prompt lengths differ, output can stop
before its ceiling, and the runtime does not expose actual token counts or finish
reasons. The initial misrouted missions used only one reviewer call.

Every task/condition used a new process, knowledge base and temporary storage
directory, with no corpus or adapter. Condition order was rotated across tasks to
reduce order effects; caches were not explicitly reset. The same checkpoint and
inference settings were used throughout.
The test assertions and reference solutions were never included in generation
prompts; no test feedback, repair, best-of-N selection or fine-tuning occurred.

The initial run contains 24 task/condition cases. After diagnosing and fixing
command matching, all eight Cognos cases were rerun with the same prompts and
settings. This is a **post-discovery diagnostic rerun**, not a new held-out
estimate. Across these runs there were **32 task/condition cases and 71 actual
model calls**. Every recorded runtime call succeeded; there were no generation
timeouts. Two separate trivial setup smokes are not included in those counts.

### Scoring and execution

The shared instruction requested Python code only and forbade input-list
mutation. The original deterministic extractor accepts a bare function or one
complete Python fence. It does not repair incomplete code, search for a better
candidate, or discard arbitrary explanatory text. Each candidate is tested in a
fresh child interpreter with a minimal environment, wall-clock timeout and POSIX
resource limits. These process limits are not a security sandbox for hostile
code. Python hash ordering is not claimed to be seeded: isolated mode ignores
`PYTHONHASHSEED`.

Failures to generate, parse or satisfy assertions remain in the denominator.
An intermediate runtime error and final functional correctness are separate
fields. The saved API response is before code extraction, but after the runtime's
CLI transport cleanup; it is not the original terminal byte stream.

## Results

| Condition | Original 64-check task passes | Audited task passes | Audited groups passed | Model calls | Total generation wall time | Mean/task |
|---|---:|---:|---:|---:|---:|---:|
| Direct, 192-token ceiling | 3/8 | **2/8** | 32/65 | 8 | 50.57 s | 6.32 s |
| Cognos, initial evaluated build | 0/8 | **0/8** | 0/65 | 23 | 137.12 s | 17.14 s |
| Direct-budget, 692-token ceiling | 3/8 | **2/8** | 39/65 | 8 | 50.33 s | 6.29 s |
| Cognos after routing repair | 0/8 | **0/8** | 0/65 | 32 | 194.43 s | 24.30 s |

The initial evaluated build already contained the runtime/fusion/build repairs
described in the [reliability report](plugin_validation_2026_11.md). It was not an
unmodified build of the original repository: that source failed Linux compilation
and used a flag rejected by the pinned CLI. The application change between the
two evaluated Cognos runs was the command-routing repair. The runner also gained
an explicit deadline guard; no timed-out case existed to change an outcome.

After routing repair, the total declared output ceiling was 5,536 tokens across
eight Cognos cases, equal to the direct-budget condition's declared total.
Actual tokens remain unknown. Its observed wall time was about **3.85 times** the
192-token direct condition's time, including repeated CLI process/model startup,
larger prompts, inference and orchestration. These are single-run measurements
on a shared CPU environment, not a dedicated hardware throughput benchmark.

### Task-level audited outcome

| Task | Behavior checked | Direct | Direct-budget | Cognos after routing repair |
|---|---|---|---|---|
| `clipped_running` | Clamp accumulated state after every addition | Fail | Fail | Fail |
| `weighted_inventory` | Preserve first occurrence through cancellation | Fail | Fail | Fail |
| `streak_spans` | Maximal runs, minimum length, exclusive end index | Pass | Pass | Fail |
| `ring_slice` | Negative and large starts, repeated wraparound | Fail | Fail | Fail |
| `interleave_tail` | Unequal tails and input nonmutation | Fail | Fail | Fail |
| `stable_top_counts` | Frequency order with stable first-occurrence ties | Pass | Pass | Fail |
| `coalesce_touching` | Normalize endpoints, sort, merge overlaps/touches | Fail | Fail | Fail |
| `alternating_checksum` | ASCII-only digits and alternating right-to-left weights | Fail | Fail | Fail |

### Why the audit changes 3/8 to 2/8

Independent inspection found that both direct `interleave_tail` answers used
`pop(0)`, mutating their inputs despite the explicit requirement. The original
purity assertion had an empty second list, so the mutating loop did not run.
One additional assertion exercises two nonempty inputs and checks both lists.

That assertion was applied uniformly to the **same saved answers**, with no new
inference or feedback. Regrading the original 64 groups reproduced the original
counts exactly. Only the two direct `interleave_tail` task outcomes changed.
The reference function passes all nine combined checks. The native answer had
already failed code extraction; its extra assertion was therefore unexecuted,
rather than an additional observed mutation failure.

Both original and audited scores are preserved. The task requirements did not
change. The supplementary assertion is explicitly marked posthoc in its fixture
and audit provenance.

### Allowing prose around code does not reverse the result

A separate saved-answer diagnostic accepts one complete Python fence even when
surrounded by explanation. It never closes a truncated fence, repairs source or
chooses among multiple blocks. It uses the original plus supplementary checks
for every condition, with zero new inference.

Fully passing task counts remain **2/8 direct, 2/8 direct-budget, 0/8 initial
Cognos and 0/8 repaired Cognos**. The relaxed diagnostic raises Cognos's partial
group counts from 0 to 8/65 initially and 13/65 after routing repair. Thus the
absence of a fully correct Cognos final answer is not solely a code-only formatting
penalty. Diagnostic details are in the archive and summary.

## What the traces explain

### 1. A deterministic routing bug bypassed code generation

In three initial Cognos cases (`streak_spans`, `ring_slice`, `coalesce_touching`),
the command matcher matched alias `train` inside `constraints`. A help-intent
word such as `start` raised the command match to 0.90. Cognos supplied
`native-memory-train` help as a deterministic draft; the sole model call was the
critic, which correctly stopped that irrelevant answer.

The delivered word/phrase-boundary repair removed those false routes. All eight
rerun missions reached drafting, review, synthesis and final review: 32 calls.
The five previously correctly routed cases retained byte-identical visible
answers. Fixing routing restored the intended path but did not solve final-answer
quality.

### 2. Synthesis destroyed a usable intermediate artifact

The initial `weighted_inventory` draft passes all eight frozen assertion groups
in a posthoc diagnostic. The final synthesis call replaced the code with a prose
description. The final reviewer approved it and incorrectly described the prose
as defining the function.

Across all five initial missions that reached synthesis, the saved final model
response equals the visible answer byte-for-byte. Four are prose only; the fifth
contains prose plus code and an explanation. The CLI cleanup did not cause that
transformation. `finalize_response` accepts a nonempty model answer, without
validating that it still satisfies the user's requested artifact format.

### 3. Model agreement did not verify algorithms

Other drafts were already wrong: lexical tie-breaking in `stable_top_counts`,
`isdigit()` accepting non-ASCII numerals and increasing weights rather than
alternating them in `alternating_checksum`, and input mutation in
`interleave_tail`. Reviewers approved these mistakes. Direct Qwen also made
substantive errors, including a missing `accumulate` import and incorrect cyclic
slicing. Increasing its ceiling helped some assertion groups, but did not add a
fully passing audited task.

These observations support external execution checks for code. Cognos's Prolog
step validates generic mission conditions; it does not execute or prove the
generated Python. Internal approval or memory curation must not be treated as an
independent correctness label for training.

## What to improve next

1. **Make output contracts explicit.** Carry requirements such as Python code or
   JSON through all roles. Validate the proposed final artifact before replacing
   a usable draft; retain a contract-valid draft if a rewrite loses the artifact.
2. **Add bounded external verification.** Compile or run tests, return concrete
   failures to one repair attempt, and preserve first/final candidates and costs.
   Compare with direct Qwen given the same feedback and budget.
3. **Keep the model loaded.** A persistent server backend would avoid the current
   process-per-call lifecycle. Measure its effect separately from answer quality.
4. **Evaluate memory where it can contribute.** Use repository conventions,
   previous fixes and cross-session corrections, with a flat-retrieval control.
   Fresh-memory pure functions do not exercise that contribution.

No format-prompt tuning or test-guided model repair was used to improve these
reported scores. The [27B assessment](research/qwen_27b_integration_2026_11.md)
develops the reusable memory, verifier, serving and adapter-training options.

## Reproduce the delivered build

Build Cognos with its normal dependencies, then build the experiment driver:

```bash
cmake -S . -B build
cmake --build build --target cognos_coding_benchmark -j
python tools/coding_benchmark.py --validate-fixtures
```

Use a wrapper around the pinned CLI to specify CPU threads, GPU layers and seed:

```sh
#!/bin/sh
exec /absolute/path/to/llama-cli --seed 42 -t 4 -tb 4 -ngl 0 "$@"
```

Make the wrapper executable, then run with fresh result directories:

```bash
python tools/coding_benchmark.py \
  --binary build/cognos_coding_benchmark \
  --model /absolute/path/to/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf \
  --llama-cli /absolute/path/to/seeded-llama-wrapper \
  --output /absolute/path/to/new-results \
  --cli-description "llama.cpp b12359; seed 42; CPU threads 4/4; GPU layers 0"

python tools/audit_coding_benchmark.py \
  --results /absolute/path/to/new-results \
  --output /absolute/path/to/new-audit
```

The original fixture remains unchanged. The delivered code includes the routing
repair; reproducing the earlier route requires the original matcher from source
baseline `9d6580da975977a3c4839b29c7a638bd5c854788` in an isolated checkout. The
archive identifies both source fingerprints and executable hashes.

## Limits of the conclusion

Eight custom tasks and one greedy configuration cannot estimate general coding
performance or establish a reliable effect size. These are not HumanEval,
SWE-bench or repository-change tasks, and custom wording does not prove freedom
from training-data overlap. Low output ceilings, role wording, quantization and
the small model all affect behavior. No peak-RAM or generated-token measurement
was available. Shared-host latency is indicative. The diagnostic rerun and extra
contract check were motivated by observed failures and are labeled accordingly.

The useful result is concrete: this tested Cognos orchestration did not improve
the small coder's final functional answers, and the records identify actionable
routing, artifact-preservation and verification problems. Whether selected
Cognos components help a stronger 27B model requires a separate controlled test.

## Later prompt-transport finding

The separate repository-inspired feedback study exposed llama.cpp's default
interpretation of backslash escapes in prompt files. The delivered runtime now
passes `--no-escape`; see the [validation report](plugin_validation_2026_11.md).
The 71 recorded calls in this original pilot contain 126 API messages and none
contains a backslash, so that particular escape transformation does not alter
their recorded message contents. The original outcomes and executable hashes
remain unchanged; they were not rerun to replace the negative results above.

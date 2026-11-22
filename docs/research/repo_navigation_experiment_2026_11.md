# Small Qwen with repository context: text search, relationships and Serena

Run date: 2026-11-22. Model: official Qwen2.5-Coder-1.5B-Instruct, Q4_K_M, local CPU inference through Cognos's actual llama.cpp runtime.

## Result

Relevant source context helped one task, but this experiment **did not demonstrate higher complete-task success from symbol/relationship retrieval than from scoped text search**. All four retrieval conditions passed the same one of eight tasks; target-only passed none. The relationship and actual-Serena conditions passed five more individual assertion groups than scoped text search, all on a single still-incomplete task.

The context-size result is also narrower than “graphs save tokens”: scoped text search was already compact, averaging 394 additional Qwen tokens. Relationship/Serena context averaged 407.25. Broad repository search supplied 1,433.75 and took substantially longer to process without improving the number of complete solutions. These are measurements of the frozen methods on this small source corpus, not a general vendor comparison or a population-level effect estimate.

## Complete observed comparison

| Condition | Fully correct tasks | Assertion groups passed | Mean added source tokens | Mean saved user-prompt tokens | Model calls | Generation/process seconds |
|---|---:|---:|---:|---:|---:|---:|
| Target file only | 0/8 | 12/56 | 0 | 137.125 | 8 | 47.464 |
| **Scoped text search** | **1/8** | **26/56** | **394.00** | **531.125** | **8** | **67.250** |
| Broad text search | 1/8 | 26/56 | 1,433.75 | 1,570.875 | 8 | 126.021 |
| Local relationship graph | 1/8 | 31/56 | 407.25 | 544.375 | 8 | 69.899 |
| Actual Serena definitions | 1/8 | 31/56 | 407.25 | 544.375 | 8 | 67.013 |

There were **40 physical model calls**, all successful at the runtime boundary. Every response passed the common code-format extraction; there were no format failures or generation timeouts. All complete-task failures are therefore functional failures under the frozen checks. Total loop wall time, including grading and controller work after preparation, was 380.572 seconds. The generation/process column includes per-call CLI/model startup but excludes retrieval, context preparation, and test execution.

The primary baseline is scoped text search. Target-only is an information-ablation diagnostic: the task references repository helper contracts, so omitting their definitions deliberately withholds useful information. Comparing that condition with retrieval does not demonstrate improved intrinsic reasoning.

### Per-task diagnostic

Each cell below is passed assertion groups out of seven. Only 7/7 is a task success.

| Task | Target only | Scoped text | Broad text | Relationships | Serena |
|---|---:|---:|---:|---:|---:|
| `collect_results` | 3 | 7 | 7 | 7 | 7 |
| `merge_packet_windows` | 2 | 3 | 1 | 3 | 3 |
| `build_retry_schedule` | 1 | 2 | 3 | 2 | 2 |
| `select_notifications` | 1 | 5 | 5 | 5 | 5 |
| `bucket_measurements` | 2 | 1 | 1 | 1 | 1 |
| `reconcile_manifest` | 1 | 1 | 1 | 6 | 6 |
| `reduce_diagnostics` | 1 | 1 | 3 | 1 | 1 |
| `plan_unique_moves` | 1 | 6 | 5 | 6 | 6 |

Partial scores are useful for diagnosis, not independent trials or an alternative definition of task success. For example, several faulty programs pass only the empty-input check. Summing correlated assertions should not be interpreted as a calibrated coding-success probability.

## What “Graphify” and “Serena” mean in this test

**The relationship condition is a local Graphify-inspired method, not the Graphify service.** It builds an explicit Python AST index of definitions, imports, and simple named calls, then traverses two call levels from public import seeds. The actual Graphify plugin was used separately for source review on its existing Cognos/WizardErasmus indexes. There is no claim that this miniature project was indexed by Graphify or that the results measure its server-side retrieval quality.

**The Serena condition uses actual Serena, not a simulation.** The accessible fork was pinned at [`ab98ea676253e7a4efee7bc9f9aa7caf51cc6c52`](https://github.com/lotuseater/serena/tree/ab98ea676253e7a4efee7bc9f9aa7caf51cc6c52), installed in an isolated virtualenv, and invoked through its Python API with the real Pyright language server. Serena package version was 1.2.0; Pyright was 1.1.403. Twenty-two recorded `find_symbol` requests returned exact, path-qualified definitions. Every returned body was independently checked against its public source-file range. There was no silent fallback from missing Serena results to AST source.

Both structural conditions deliberately use the same host-selected symbol policy and the same source formatting. Their eight prepared prompts are byte-identical; their generated answers are correspondingly identical. This establishes backend fidelity under this policy, not two independent successful algorithms or evidence that Serena's own autonomous navigation beats another method. Qwen did not choose or issue any retrieval calls.

The actual Serena batch reported 0.815 seconds of startup and 1.956 seconds inside its adapter; the enclosing Python process took 3.382 seconds for all 22 lookups. That is one shared batch, not a cold-start measurement for every task. Installing dependencies is outside those timings. Context-packing/tokenizer instrumentation is recorded separately and is not included in model-generation time.

Before the coding run, a separate capability smoke test exercised overview, definition, reference, and declaration lookup. Both Pyright and Jedi reference lookup returned an aliased import but missed the subsequent alias call in that small case; declaration lookup on the call resolved correctly. This limits claims about complete reference coverage. [Pinned Serena symbol-tool implementation](https://github.com/lotuseater/serena/blob/ab98ea676253e7a4efee7bc9f9aa7caf51cc6c52/src/serena/tools/symbol_tools.py).

## Frozen task and retrieval design

The public corpus contains **26 files, including 25 Python modules, totaling 10,160 bytes**. It is newly authored for this mechanism study, with eight stubbed job functions, current parsing/output helpers, ordinary unrelated utilities, and several explicitly deprecated APIs with colliding function names. Target imports identify the current modules. This resembles a small multi-file maintenance task but is not a production issue in WizardErasmus, SlavaTask, Codex or Pi.

The task specification and existing target module are identical in all conditions. The target imports remain present when the generated function is executed. The model is asked for a complete replacement function in one Python code block, with no prose finalizer. All helpers and their contracts are public source. The reference implementations and 56 final assertion groups reside outside the project given to Serena or searched by ripgrep.

The retrieval policy derives its seed symbols from the target's actual public imports, not from the grading fixture's expected solution. The fixture's seed list is checked against that automatic derivation. No hidden outcome, reference answer, or test name enters ranking, generation, or selection.

- **Scoped text search:** exact-word ripgrep over the public helper identifiers, using known import paths and one level of imported modules. It ranks definition/path matches and emits nonduplicated line windows. Candidates outside those public import paths are excluded. This is an import-aware line-excerpt baseline, not every possible text-search strategy.
- **Broad text search:** the same identifiers and ranking, allowing matches elsewhere in the repository. Its larger context combines extra source, different ordering, and irrelevant hits; any outcome difference cannot be attributed to token count alone.
- **Relationships:** named-call/definition/import traversal, up to depth two, with complete individual symbol bodies.
- **Serena:** identical predeclared symbol selection, obtaining every body from the actual tool response and normalizing source-range headings.

All retrieval conditions have a **1,500-token maximum for added context**, measured with the checkpoint's actual GGUF tokenizer. Whole blocks that do not fit are skipped, rather than cut into a hidden answer fragment. The cap is an upper bound; methods are not padded to equal lengths. In fact, the primary scoped and structural conditions use far less than the cap.

The source project, task fixture, prompts, tokenizer, model, runtime binary, wrapper, navigation runner, common grader and Serena adapter are fingerprinted. The implementation files are snapshotted before inference. The binary and all snapshotted implementation hashes remained unchanged during the 40 calls. Condition order rotates across tasks; operating-system/model caches were not explicitly reset.

### Fixture review before generation

Independent review ran all 56 reference groups successfully and checked contract completeness, source isolation, current/legacy disambiguation, and nonempty mutation cases. It caught a weak clamp-tie check: the original raw scores were already descending, so a wrong sort-before-clamp implementation could pass. The input order was corrected before any navigation inference, and the final fixture was frozen afterward. An always-empty implementation was also rejected for every task.

The final fixture SHA-256 is `e275313c8ef057fc209e54c3903635cb5d54292aa063f891935bb7fcf5d54a95`. The public source-manifest SHA-256 is `d1d006f3e7b12e8bf5d2e35e5202e18fca94396607e8251ef240ac39b699d897`. The tasks do not repeat previous task IDs or contracts, although general algorithm families such as interval processing recur. Newly written tasks do not prove freedom from pretraining overlap.

## Runtime and prompt fidelity

The model artifact is the official `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF` Q4_K_M file, revision `f86cb2c1fa58255f8052cc32aeede1b7482d4361`, with SHA-256 `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`. Inference uses llama.cpp b12359 / `b1b770d90d94cad9e9ea5b993bdbc383a522fb28`, CPU only, four generation and four batch threads, temperature zero, seed 42, a 4,096-token context and a 512-token output ceiling per call. No weights, adapters, training, persistent memory, or remote inference are added.

This run occurs **after** fixing Cognos to pass `--no-escape`. The preceding feedback study exposed the pinned CLI's default escape-sequence reinterpretation. Three actual tokenizer probes and a recording-executable regression validate that targeted fix; the old runtime binary fails the new regression. The real CLI still trims one terminal newline and applies its chat template. Token counts in this report are exact GGUF tokenizations of the saved text, not measured final chat-template input usage or actual generated-token usage. The runtime exposes neither usage nor finish reason.

Each candidate is evaluated in a disposable copy of the source project using isolated Python execution, a wall deadline, and POSIX CPU/memory/file limits. This is resource containment, not a security sandbox. No execution result is returned to Qwen in this experiment; there is no repair loop or best-of selection.

## What the failures show

The retrieved sources were useful but insufficient:

- `collect_results` gained the repository's tuple/dict/score conventions and passed all checks in every retrieval condition.
- The structural `reconcile_manifest` output used the dictionary/numeric-version representation correctly and passed 6/7, but omitted the requested name ordering. Scoped text already contained the helper's dictionary-return docstring and complete return statement. The difference therefore cannot be explained simply as absent information; layout, ordering, completeness, and model sensitivity all vary.
- `merge_packet_windows` attempted to mutate a tuple, merged touching windows, and passed a length where the output helper expects a stop coordinate.
- `build_retry_schedule` used input positions as attempt numbers, failed to accumulate elapsed ticks, and appended an over-budget attempt before stopping.
- `select_notifications` mutated `last_seen`, changing later filtering and violating the input contract.
- `bucket_measurements` unpacked invalid parser results and constructed a dictionary/list iteration incorrectly.
- `reduce_diagnostics` skipped the decode step and passed raw strings to helpers expecting parsed tuples.
- `plan_unique_moves` omitted invalid-normalization rejection and checked uniqueness before normalization.

These are observed generated-code defects. More accurate source navigation alone does not guarantee that a 1.5B model will follow an API or preserve every task constraint. Executable checks and bounded repair address a different failure stage; the separate [feedback experiment](repo_feedback_experiment_2026_11.md) tests that mechanism with its own controls and limitations.

## Reproduction and evidence

Use the checked-in `tests/fixtures/repo_navigation/project` as the public project and keep `tasks.json` outside it. Install the pinned Serena fork in its own environment. The runner creates the minimal read-only project configuration automatically.

```sh
python tools/repo_navigation_benchmark.py prepare \
  --output /absolute/new-navigation-results \
  --model /absolute/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf \
  --tokenizer /absolute/llama-tokenize \
  --serena-python /absolute/serena-venv/bin/python

python tools/repo_navigation_benchmark.py run \
  --prepared /absolute/new-navigation-results \
  --model /absolute/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf \
  --binary /absolute/build/cognos_coding_benchmark \
  --llama-cli /absolute/seeded-four-thread-cli-wrapper
```

The [combined summary](../evals/local_qwen_transfer_2026_11/summary.json) and [raw evidence archive](../evals/local_qwen_transfer_2026_11/results.zip) retain source manifests, frozen tasks, actual Serena outputs, ripgrep output, packed contexts, every prompt/response/candidate, final checks, timings and implementation snapshots. The archive's `navigation/` directory contains this experiment. No model weights or inference binaries are included.

For practical use, start with scoped source reading when imports already identify a small helper module. Add symbol/relationship tools when they make source discovery or context selection more reliable, and measure complete task success on the intended repositories. This pilot supports useful context delivery and exposes remaining code-generation errors; it does not establish a complete-task advantage for a graph backend, general large-repository navigation ability, or a quantitative benefit for a 27B model.

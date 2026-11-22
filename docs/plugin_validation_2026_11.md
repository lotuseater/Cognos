# Plugin trials and Cognos reliability validation

Date: 22 November 2026. Source baseline:
`9d6580da975977a3c4839b29c7a638bd5c854788` on `master`.

This work used connected services to inspect Cognos, check external documentation
and research, and obtain a real local inference runtime. The resulting changes
address observed defects. The coding comparison and 27B assessment have separate
reports so that regression results are not mistaken for model-quality gains.

- [Small-Qwen coding experiment](coding_benchmark_2026_11.md)
- [Qwen 27B integration assessment](research/qwen_27b_integration_2026_11.md)
- [Other repositories and transferable mechanisms](research/repository_transfer_review_2026_11.md)
- [Fresh feedback experiment](research/repo_feedback_experiment_2026_11.md)
- [Repository navigation with text search, relationships and actual Serena](research/repo_navigation_experiment_2026_11.md)

## Plugin trials

| Plugin | Actual operation | Result and limitation |
|---|---|---|
| GitHub | Read the private repository at a pinned commit, inspect branch/tree and permissions, retrieve official llama.cpp release metadata | Connected access worked. The local source tree matched the remote Git tree exactly before edits. Publishing uses a separate branch. |
| Graphify | Inspect indexed structure, callers, paths and tests; recall stored guidance for the changed areas | Useful navigation at the same source commit. Some C++ member calls and test links were absent; source inspection was required. Memory recall returned no stored guidance. |
| Context7 | Resolve llama.cpp and Qwen documentation; query CLI, server, reasoning and chat APIs | Documentation queries worked. An older Qwen excerpt disagreed with newer llama.cpp reasoning controls, so current upstream source and an actual executable test resolved compatibility. |
| Hugging Face | Search official Qwen repositories; read cards/configuration/file metadata; discover available Space tasks | Found the exact 27B families and a CPU-suitable official coder GGUF. Space discovery did not advertise generic text generation. Public weights were downloaded normally and checksum-verified; no remote compute job was created. |
| SciSpace | Search and extract memory, self-refinement and adapter-training research | Discovery worked. Some results were related work rather than the requested paper, and extraction omitted details; original papers supplied the final experimental qualifications. |
| Wolfram | Evaluate the scalar fusion update and its uncertainty floor | Two Wolfram Language evaluations confirmed duplicate precision accumulation and order dependence after flooring. Some Wolfram Alpha subqueries returned no useful result. |
| Personal Context and Library | Resolve the earlier probabilistic project and retrieve its exact source archive | Found the retained Probabilistic Tracker snapshot; archive SHA and all 712 internal checksum entries matched. No live GitHub identity was established. |
| Serena, installed from the accessible pinned fork | Run actual Python language-server overview, definition, reference and declaration tools; supply recorded definitions to the coding experiment | Source-path disambiguation and alias declaration lookup worked. Reference lookup alone missed a downstream alias call in the smoke corpus. No Serena connector was exposed; no login was needed. |
| Data validation skill | Independently audit experimental controls, fixtures, accounting and conclusions | Kept source review, retrieval fidelity, model accuracy, format failures and generation-only timing distinct; same-task diagnostic reruns are labelled explicitly. |

Private Cognos source was not included in the generic model/research/math queries.
Model metadata and paper results are evidence for design choices, not measurements
of Cognos accuracy. No browser sign-in was needed for these operations.

## Repairs

### Command routing

The real coding experiment exposed a deterministic false route: the alias
`train` matched the substring inside `constraints`. A help-intent word such as
`start` then elevated an ordinary coding request to `native-memory-train` help.
Three initial native cases reached only the reviewer, never code generation.

Command and alias mentions now use ordered words with boundaries. Case,
punctuation, hyphen/space command phrases and legitimate aliases still work;
underscores remain part of identifiers, and repeated phrase words retain order.
Nineteen focused checks cover both the false route and supported command help.
The new regression fails against the original matcher and passes after repair.
The original model experiment is retained; the routing repair has a separately
labeled diagnostic rerun in the coding report.

### Evidence fusion

`EvidenceFusionEngine` now rejects unknown hypotheses, nonfinite readings and
nonpositive uncertainty. It suppresses a repeated normalized observation when
the hypothesis, channel, nonempty provenance, value and uncertainty all match.
Anonymous observations and genuinely different readings remain separate.

Raw observations are retained, and the trace records accepted, duplicate and
rejected counts. An empty or entirely invalid set requests replanning and does
not claim an observed winning hypothesis. Existing valid-input priors, clamps
and decision thresholds remain in place.

This is exact-observation deduplication. It does not estimate arbitrary
correlation between sources or turn heuristic confidence into calibrated
probabilities. First-occurrence order is preserved: the existing uncertainty
floor makes reordered updates observably different.

### Local model output and CLI compatibility

The old cleaner discarded short answers and broad categories of Markdown-like
text. A standalone helper now preserves short responses, indentation, internal
blank lines, blockquotes, code and embedded `FINAL:`/`VERDICT:` examples. It
unwraps the requested `FINAL:` envelope only at the response start and keeps
analytic verdicts intact.

Transport cleanup recognizes the complete known CLI banner, the exact supplied
prompt echo (including the current 500-byte abbreviation), and one terminal
exit footer. Independent review caught two over-cleaning cases before delivery:
ordinary `Loading model...` answer text and an answer ending in `Exiting...`.
Regression checks cover both.

Actual inference with official llama.cpp `b12359` exposed rejection of the old
`--conversation` flag. The runtime now relies on this CLI's default chat mode.
The existing single-turn, reasoning, prompt-file and output options remain.
Windows stderr redirection uses `NUL`, and MSVC compiles UTF-8 literals explicitly.
Windows execution was not available in this environment.

The fresh repair experiment exposed another input-side defect: the pinned CLI
interprets backslash escapes after loading a prompt file unless `--no-escape`
is set. Python literals, regular expressions, JSON and paths could therefore
change between the recorded API request and model input. The runtime now passes
`--no-escape`. Three probes with the actual pinned tokenizer confirmed that
default file loading changes the test prompts, while literal file loading
matches literal stdin. A separate regression invokes the actual Cognos runtime
through a recording executable and checks exact UTF-8 prompt bytes, literal
mode, shell argument quoting and temporary-file cleanup. It fails against the
previous binary and passes after the fix. These checks do not run model inference.
The byte assertion applies to the file/subprocess boundary: the real CLI still
removes one terminal newline and applies its chat template. The tokenizer probe
does not establish byte-for-byte identity of that final model input.

The completed affected feedback run remains in the evidence. Its follow-up
changes candidate framing and prompt transport on the same tasks and is a
development diagnostic, not an independent held-out result.

### Trace serialization

A shared JSON helper escapes every ASCII control character and emits finite
floating-point numbers independently of locale. Rejected NaN/Infinity readings
are serialized as JSON `null`, alongside the rejection count, rather than
creating invalid JSONL. Raw in-memory observations remain available for audit.

### Setup preview

`tools/setup_local_llm.py --dry-run` returns before resolving download tooling,
creating directories, downloading a model or updating the active-model pointer.
Existing-model activation and successful-download activation still work; failed
downloads do not overwrite the pointer.

### Linux build and focused tests

The original source failed to compile with GCC 14 because `problog_bridge.cpp`
used `std::fabs` without `<cmath>`, and `KnowledgeBase::rebuild_indexes` passed
different unsigned integer types to `std::max`. Both were repaired directly.

`COGNOS_TESTS_ONLY=ON` builds the focused regressions without SWI-Prolog, ProbLog,
SQLite or model files. Normal full builds retain the existing smoke suite.

## Validation

Environment: Linux x86-64, GCC 14.2.0, CMake 4.4.5, Ninja 1.13.2,
SWI-Prolog 9.2.9, SQLite 3.46.1 and Python 3.12 with ProbLog 2.3.0.
Dependencies were installed into a user-writable directory. SWI's library
autoload index was generated after extracting its Debian packages.

| Check | Observed result |
|---|---|
| Original baseline full build | Failed on the two Linux compilation errors above |
| Baseline plus only those two compile repairs | All 108 existing smoke cases passed |
| Updated full build | Passed |
| Updated full CTest suite | All seven registered targets passed; 108 existing smoke cases, 86 focused checks, and three prompt-transport scenarios |
| Focused-only configure/build/CTest | All five targets passed without the full reasoning/model dependency stack |
| Command-routing regressions | 19 passed; the original matcher fails the new substring regression |
| Evidence-fusion regressions | 10 passed |
| Runtime-output regressions | 48 passed |
| JSON utility regressions | 4 passed |
| Offline model-setup regressions | 5 passed |
| Literal prompt transport through actual Cognos runtime | Three scenarios passed; old binary fails the new regression; no model inference |
| Actual pinned llama tokenizer file/stdio comparison | Three literal-mode matches; default escape processing changes all three probes |
| Runtime helper and translation-unit warnings | GCC C++23 with `-Wall -Wextra -Wpedantic -Werror` passed |
| Runtime-output AddressSanitizer and UndefinedBehaviorSanitizer | 48 checks passed; leak detection disabled because this environment's tracing prevents LeakSanitizer |
| Command-routing AddressSanitizer and UndefinedBehaviorSanitizer | 19 checks passed with the same leak-detection limitation |

These counts describe regression validation. They do not demonstrate a coding
accuracy gain. Actual model behavior, latency, task-level failures and comparison
limits are recorded in the separate coding report.

### Reproduce the focused checks

```bash
cmake -S . -B build/focused -DCOGNOS_TESTS_ONLY=ON
cmake --build build/focused -j
ctest --test-dir build/focused --output-on-failure
```

For the full suite, install the normal project dependencies, configure and build
without `COGNOS_TESTS_ONLY`, then run `ctest --test-dir build --output-on-failure`.
The [build guide](real_reasoners_build_and_test.md) covers the reasoning backends.

## Primary runtime references

- [Pinned llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b12359)
- [CLI framing source](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/tools/cli/cli-context.cpp)
- [Prompt echo source](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/tools/cli/cli-ui.h)
- [Prompt escape default](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/common.h)
- [Prompt-file escape processing and literal-mode flag](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/common/arg.cpp)
- [Server API documentation](https://github.com/ggml-org/llama.cpp/blob/b1b770d90d94cad9e9ea5b993bdbc383a522fb28/tools/server/README.md)
- [Microsoft source/execution character-set guidance](https://learn.microsoft.com/en-us/cpp/build/reference/source-charset-set-source-character-set?view=msvc-170)

Model and research references are listed in the 27B assessment and coding report.

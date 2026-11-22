# Native Codex token usage: investigation and required repeat

## Status

**Actual input, output, cached-input and reasoning-output usage for the completed Codex experiments has not been recovered.** Their native fields remain `null`. The instrumented repetitions measured clocks and visible tool traffic, but they do not satisfy the user's request for actual token costs. The Codex comparisons must be repeated in an execution environment whose native counters are captured successfully first. A parser or a synthetic test is not a completed experimental repeat.

The matched Qwen repetitions are different: all 84 physical calls were repeated with native llama.cpp prompt and generated-token counters. They total **24,434 input + 9,476 generated = 33,910 tokens**, counting shared calls once. Their prompts, answers and saved pass/fail outcomes match the originals. See [the Qwen report](expanded_feedback_experiment_2026_11.md) and its linked raw data.

## What was inspected

The installed binary reports `codex-cli 0.172.0-alpha.2`; its exact runtime commit is unavailable. The supported schema generator emits the native token fields. The local session directory contains no records. The supported, redacted `codex doctor --json` diagnostic reports zero active and archived rollouts, missing state/thread-history/log databases, and no running background server. The normal local daemon version request cannot connect to its control socket.

The configuration loads, authentication is configured, and the diagnostic Responses WebSocket handshake succeeds. These observations do not establish model-token usage, but they show why requesting another login is not a supported remedy for the observed startup problem. The earlier exec attempts fail during in-process app-server initialization with a read-only-filesystem error, before a model response or usage event is available. Redirecting the documented log and SQLite paths does not resolve it. No model token total is inferred from these failed probes.

The Codex home is a read-only mount and `installation_id` is absent. An [OpenAI repository issue and contributor explanation](https://github.com/openai/codex/issues/51293) describe the same symptom and required writable initialization state. This supports the state-initialization explanation; it does not identify the exact failing syscall in this installed binary. The attempted tracing facility itself was unavailable. No home variable, access rule, credentials or mount was changed to bypass the managed environment.

An independent fresh collaboration agent was asked to find and report actual counters. It found no exposed usage object or counter interface and returned unavailable fields. The shell tool's `original_token_count` is an approximate count of command output, and output-token limit arguments are limits; neither is native solver usage. The root independently checked the exposed tool catalog and found no current-session native usage endpoint. The connected Gateway server inventory is empty, so no alternate registered machine is available for a proper CLI rerun.

Selected redacted observations, the installed protocol schema and source links are retained under [docs/evals/codex_native_usage_2026_11](../evals/codex_native_usage_2026_11/). The raw doctor report, credentials and full unrelated session content are not included.

## Final genuine acceptance preflight

After the user reiterated that missing-data experiments must be repeated properly, one normal CLI preflight was run with `codex exec --json` and a request to reply `OK`. It used the existing configuration and authentication. It exited **1 after 7.683 seconds**, without timeout, with zero stdout bytes, no thread-start event and no native counter snapshot. Stderr again identified read-only app-server initialization failure.

The gate classified it as `initialization_failed_no_counters`. Because no thread was created, no fresh-thread claim was made; diagnostic checkpoint mode retained every task-usage field as null. The [capture receipt](../evals/codex_native_usage_2026_11/preflight_capture_receipt.json) and [gate record](../evals/codex_native_usage_2026_11/preflight_native_usage_gate.json) preserve the exact command, process status, clocks and source hashes. The acceptance preflight failed, so no further benchmark was launched.

The new [importer and capture guide](codex_native_usage_import.md) has **34 passing synthetic offline tests**. Peer review identified and fixed two future-accounting risks: an after-capture reset below the starting baseline could undercount, and a hardlinked output could overwrite its input evidence. These tests validate the tool; they do not turn the failed preflight into a successful repeat.

## What the actual counters mean

The official [non-interactive CLI documentation](https://learn.chatgpt.com/docs/non-interactive-mode) documents `codex exec --json` and the completion usage object. The [app-server protocol](https://learn.chatgpt.com/docs/app-server) emits `thread/tokenUsage/updated` notifications. These are suitable native sources when their event stream is available. They are not exposed by the collaboration tool used for the completed trials.

The current official [exec implementation](https://github.com/openai/codex/blob/main/codex-rs/exec/src/event_processor_with_jsonl_output.rs) copies its most recent cumulative thread total into `turn.completed.usage`, and defaults to zeros when it has no usage notification. Therefore a resumed-thread completion must not automatically be treated as an isolated task total. This behavior is verified in current upstream source; the installed schema was separately extracted, and an exact binary/source-commit match is not claimed.

Correct accounting preserves these distinctions:

| Field | Interpretation |
|---|---|
| Input | All native processed input counted by the runtime, including its cached subset |
| Cached input | Subset of input; retain separately rather than adding it again |
| Uncached input | Input minus cached input, when cached input is known |
| Output | Native generated output, including the reasoning subset |
| Reasoning output | Subset of output; do not add it again to total |
| Non-reasoning output | Output minus reasoning when known; includes more than the final user-visible answer |
| Total | Input plus output |
| Cache-write input | Separate optional audit field; preserve runtime semantics rather than inventing a conversion |

The [official reasoning guide](https://developers.openai.com/api/docs/guides/reasoning) exposes reasoning in output details. Retokenizing visible text cannot recover hidden reasoning, every replayed context, caching behavior, or provider framing. Asking an agent to report its own usage is useful only if it reads a native counter or invokes a counter-reading tool. Self-estimation is not a substitute.

Cumulative thread snapshots must not be summed. The latest-response field can also be re-emitted when rate-limit state changes, and some context-size recalculations are estimates rather than inference usage. Correct extraction requires either a confirmed fresh thread with a complete capture or a validated starting checkpoint and final snapshot for the same thread. Missing data stays missing.

## Improvement and repeat acceptance criteria

The strict native-usage importer added in this change accepts supported actual usage-event formats, records source hashes, keeps unknown fields null, and fails when a reliable measurement cannot be established. Its synthetic regression cases test parsing and accounting; their numbers are not reported as experimental usage. A captured failed CLI startup is also passed through the gate to verify that absent native usage is rejected.

A proper repeat must satisfy all of the following before being described as complete:

1. A tiny real preflight run produces a supported native usage event on the intended model/runtime. Save the runtime version, exact command, event bytes, and capture boundaries. A successful authentication handshake alone is insufficient.
2. Every scored run uses fresh, isolated source and a declared model configuration. Capture actual cumulative counters from a verified fresh thread, or record an explicit baseline before work and subtract it from the final snapshot. Keep failures, interrupted attempts and retry costs in the accounting.
3. Include all helper stages. Note producers and independent reviewers have their own actual captures; charge shared drafts to each compared policy and once in physical totals. Native parent and child usage must not be silently omitted or double-counted.
4. Preserve frozen task contracts and predeclared budgets, with source-bound executed public and private checks. No candidate changes after grading and no hidden-feedback repair disguised as a fresh comparison.
5. Report input, output, total and available cached/reasoning subdivisions alongside time and requirement-level quality. Keep per-run records and physical totals, with missing counts invalidating a complete native-usage comparison.

The present managed environment cannot pass step 1. The empty Gateway inventory provides no alternate runner. Consequently no further proxy-only Codex trial is counted as a proper repetition. A supported writable Codex runner, or access to an actual native usage export for the existing sessions, is needed to close the measurement gap. An export could recover historical measurements; otherwise a new fully captured experiment is required. This remains outstanding, not silently waived.

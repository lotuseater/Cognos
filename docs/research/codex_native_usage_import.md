# Capture and import actual Codex token usage

`tools/import_codex_native_usage.py` reads native Codex usage events and fails closed when they cannot support a measurement. It does not run a model, estimate tokens from text, or recover inaccessible server logs. The November 2026 Codex experiments still need actual-token repeats on a runner that exposes native counters; this tooling does **not** complete those repeats.

The current investigated executor has no saved rollouts or accessible running daemon. Its CLI fails during initialization on read-only runtime state. Authentication diagnostics succeeded. Changing login, estimating visible text, or asking an agent to guess its consumption would not resolve that evidence gap.

## A required preflight before any larger repeat

Run this only on an executor where the normal Codex CLI can initialize. Use a genuinely new thread, with no resume, fork, or inherited usage. Verify its returned identity. A new process alone is not proof that the underlying thread is new.

The following is a **command template, not a recorded successful run**. It preserves stdout events and stderr, checks one tiny real response, and blocks the larger benchmark unless both the process and native-counter gate succeed. It changes no home, authentication, configuration, trust, or permission setting.

```bash
set -eu
mkdir -p native-preflight
codex_version="$(codex --version)"
codex_status=0
codex exec --json 'Reply with exactly OK.' \
  > native-preflight/events.jsonl \
  2> native-preflight/stderr.log || codex_status=$?

python tools/import_codex_native_usage.py native-preflight/events.jsonl \
  --runtime-version "$codex_version" \
  --native-source --capture-complete --fresh-thread \
  --process-exit-code "$codex_status" \
  --stderr-capture native-preflight/stderr.log \
  --output native-preflight/usage.json

test "$codex_status" -eq 0
# Only after both preceding commands succeed: start the instrumented benchmark.
```

The operator must inspect that the tiny response completed and the imported record has `status: "available"`. Repeat the same capture procedure for every benchmark task, preserving its exact prompt, model/version, settings, source identity, and result. The preflight is an additional call and must be accounted for separately. Do not replace an actual measured task with the preflight's counters. Failed coding attempts still incur tokens and remain in efficiency totals.

This importer exits **2** when usage is missing, unconfirmed, inconsistent, or cannot be attributed. Unknown counters stay `null`. `diagnostics.usage_state` distinguishes absent counters, unconfirmed zero defaults, invalid evidence, and a nonzero process exit accompanied by the known CLI initialization-error marker. The stderr text is never copied into the metadata report. A failed coding task may nevertheless have valid nonzero usage; availability of its accounting does not imply task success.

## Supported native event sources

| Source | Cumulative counter selected | Thread identity |
|---|---|---|
| App-server JSONL notifications | `thread/tokenUsage/updated` → `params.tokenUsage.total` | `params.threadId` or a matching expected ID |
| Rollout JSONL | `event_msg` / `token_count` → `payload.info.total_token_usage` | `session_meta.payload.id`, or explicit `--thread-id` |
| `codex exec --json` | `turn.completed.usage` | `thread.started.thread_id`, or explicit `--thread-id` |

The final valid cumulative snapshot is selected. Repeated notifications and completion totals are **not summed**. `last_token_usage` is never used: rate-limit updates can re-emit it, and context-size recomputation can put estimates there. Current exec source copies cumulative thread totals into its completion usage, so a resumed thread needs a starting baseline. Do not combine mirrored exec, rollout, and app-server streams; the importer rejects mixed formats and mixed thread identities.

The source must be a completed, stable JSONL file, not an actively changing stream. The report binds the bytes read with SHA-256, records the supplied runtime version and thread identity, and exports counters and metadata only. It does not export chat messages, tool text, or reasoning text. `--native-source` and `--capture-complete` are explicit operator attestations, **not cryptographic proof** of origin or completeness. A synthetically constructed JSON file is not benchmark evidence just because it satisfies the schema.

## Existing threads: capture a baseline without claiming a fresh start

Before the measured work begins, save its current native cumulative usage and import a checkpoint:

```bash
python tools/import_codex_native_usage.py before.jsonl \
  --runtime-version 'THE_ACTUAL_CAPTURE_VERSION' \
  --native-source --capture-complete --checkpoint \
  --output before-usage.json
```

This returns `status: "checkpoint_available"`, stores the cumulative snapshot, and leaves task `native_usage` null. It makes no claim about which previous task incurred those counters. It is suitable for a resumed or forked thread. The checkpoint must precede the measured work; the operator is responsible for that boundary and for excluding concurrent work in the same thread.

After the task finishes and its final usage update has arrived:

```bash
python tools/import_codex_native_usage.py after.jsonl \
  --runtime-version 'THE_ACTUAL_CAPTURE_VERSION' \
  --native-source --capture-complete --baseline before-usage.json \
  --output task-usage.json
```

The importer subtracts the baseline's **final cumulative snapshot**, not its previously attributed interval. The after-capture must be a continuation: its first observed counters must be at least the baseline counters. Re-emitting the exact baseline is allowed; replaying earlier history is unsupported. This prevents a continuation that resets below the baseline and later rises above it from being silently undercounted. Both captures must have the same thread ID, source format, and supplied runtime version. Decreasing counters, negative differences, and invalid subset differences are rejected. A zero interval requires `--confirmed-zero-evidence` with specific independent evidence: an all-zero exec default or unchanged old snapshot alone cannot establish zero consumption.

## Accounting contract

- `input_tokens` includes `cached_input_tokens`; `uncached_input_tokens = input_tokens - cached_input_tokens` when both are known.
- `output_tokens` includes `reasoning_output_tokens`. Do not add reasoning a second time. “Output” is not necessarily just the visible final answer.
- `total_tokens = input_tokens + output_tokens`. A supplied inconsistent total is rejected, including a context estimate with zero component counters.
- `cache_write_input_tokens` is retained separately when available and is not added to input or total automatically.
- Counters must be nonnegative integers; booleans, floats, negative values, and impossible cache/reasoning subsets are rejected. Missing optional subsets remain null. If either endpoint of an interval lacks a subset counter, its interval value remains null.
- Exact duplicate snapshots are counted for audit, not charged again. Resets are rejected rather than silently repaired with maxima. Fork history cannot be attributed to a fresh task.
- No counter source means unavailable usage, never zero. Missing input/output cannot be reconstructed from time, tokenized tool traffic, or an agent's self-report.

Use one isolated thread per task when practical. If a controller and several subagents use different threads, import each thread separately and keep their task mapping. Do not count inherited fork history twice. The importer does not discover a child-thread registry or establish complete parent/subagent coverage by itself. It validates the supplied reported counters; it cannot recover unreported provider usage or detect resets that occurred entirely outside the captured interval.

## Offline verification and source limits

```bash
python -m unittest discover -s tests -p test_import_codex_native_usage.py -v
```

All test events are explicitly **synthetic**. They cover cumulative replay, baseline subtraction, cache/reasoning subsets, missing fields, context estimates, unconfirmed zeros, counter resets, mixed identities/formats, forks, partial/invalid logs, source hashes, privacy, and the CLI gate. They do not measure model consumption or validate a successful native inference in the blocked executor.

The installed `0.172.0-alpha.2` app-server schema was inspected directly. Behavior was also checked against current official source, but that binary's exact source commit is unknown. Revalidate source semantics if the runtime changes.

Primary references:

- [Codex app-server notifications](https://learn.chatgpt.com/docs/app-server).
- [Non-interactive Codex and JSON events](https://learn.chatgpt.com/docs/non-interactive-mode).
- [Exec completion accounting implementation](https://github.com/openai/codex/blob/main/codex-rs/exec/src/event_processor_with_jsonl_output.rs).
- [Responses usage adapter](https://github.com/openai/codex/blob/main/codex-rs/codex-api/src/sse/responses.rs).
- [Reasoning token accounting](https://developers.openai.com/api/docs/guides/reasoning).
- [Core token-count/context handling](https://github.com/openai/codex/blob/main/codex-rs/core/src/session/mod.rs).

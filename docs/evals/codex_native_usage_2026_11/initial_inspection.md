# Native Codex usage investigation

## Outcome

No actual token counters were recovered. No additional codex exec smoke was attempted because no permitted initialization fix was identified. Doctor did perform its supported provider-route and WebSocket-handshake diagnostics; those checks returned no model turn or usage record. Unavailable usage must remain unavailable, not be recorded as zero or replaced with a text token estimate.

The installed CLI is 0.172.0-alpha.2. The Codex home is a read-only mount. Its installation_id file is absent. The supported redacted doctor report found zero active and archived rollout files, missing state/thread-history/log databases, and no running background server. Configuration loaded; the diagnostic WebSocket handshake succeeded. Therefore absent API-key environment variables are not the demonstrated startup blocker.

The prior parent's exec probes (default and redirected SQLite/log paths) failed with EROFS during app-server client initialization. An OpenAI repository issue reports the same failure; the maintainer explanation says ephemeral mode still requires writable runtime state under CODEX_HOME, including installation_id. This explains why log and SQLite redirects do not solve the general requirement. The precise failing syscall in this binary was not directly observed, so installation_id is a source-supported likely failing dependency, not a traced result.

The supported daemon version command failed to connect to the normal local control socket with EPERM. No daemon was started, no undocumented endpoint was called, no credentials were read or copied, and no permission, trust, rule, or home-directory settings were changed. Doctor inspected auth through its supported redacted diagnostic interface only.

## Accounting contract for a strict importer

1. Input already includes cached input. Preserve cached_input_tokens as a subset; derive uncached_input_tokens = input_tokens - cached_input_tokens. Do not add cached input to input again.
2. Output already includes reasoning output. The Codex Responses adapter copies response.output_tokens unchanged and separately copies output_tokens_details.reasoning_tokens. Total processed tokens = input_tokens + output_tokens. Do not add reasoning tokens again.
3. The native rollout info.total_token_usage and app-server tokenUsage.total are cumulative snapshots for a thread. Sum neither snapshot stream. Select the final valid snapshot for a confirmed fresh thread, or subtract an explicit valid baseline for a bounded interval.
4. last_token_usage normally stores the latest response's usage increment, but token_count events can repeat it when only rate limits change. Summing every last record overcounts.
5. Context recomputation can produce a synthetic last_token_usage with zero input/output/cache/reasoning components and an estimated total_tokens. The presence of a native token_count record alone does not establish that every contained total is an actual provider usage record.
6. Current exec source handles ThreadTokenUsageUpdated by retaining the whole usage object and builds turn.completed.usage from usage.total. A resumed or forked thread therefore needs an explicit baseline, despite field comments referring to the turn. A new exec process is not by itself proof of a fresh thread.
7. Current exec source returns Usage::default() when no usage notification has arrived. An all-zero completion payload alone is therefore not affirmative proof of zero model consumption. Missing/failed usage must stay unavailable.
8. For a strict OpenAI-record importer, validate integer nonnegative counters, cached <= input, reasoning <= output, and (when native total_tokens is supplied as a model-usage total) total_tokens == input_tokens + output_tokens. Preserve original JSON and source/version metadata. Reject estimate-only records and flag decreasing/reset cumulative counters or missing baselines; do not silently take maxima or splice unrelated sessions.
9. Do not merge exec completion totals, live app-server totals, and rollout totals additively. They can represent the same usage. Key by thread and segment, and avoid recounting copied fork history.
10. The installed app-server schema also contains cacheWriteInputTokens. Preserve it as an extra audit component; do not add it to total input automatically.

## Evidence and limits

observations.json contains compact local observations. installed_usage_schema_extract.json was generated directly by the installed CLI without starting inference. sources.json lists primary source URLs and retrieval references. The public source was inspected at current main; the local diagnostic reports its commit as unknown, so exact build-source identity is unverified. No actual runtime usage was inferred from schema, code, visible text, reasoning length, or diagnostic timing.

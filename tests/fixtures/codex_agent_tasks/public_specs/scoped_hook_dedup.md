# Scope hook-emission deduplication and make clock rollback safe

Add optional scope isolation to the existing persisted hook-emission deduplicator. Extend `should_emit(hook_name, content, ttl_seconds=DEFAULT_TTL_SECONDS, *, scope="")`; calls omitting scope retain their existing behavior. Distinct `(hook_name, scope)` pairs must not suppress each other, even for identical content or names containing separators, quotes or JSON-looking text. Treat the strings literally; do not normalize paths or case.

Extend `reset(hook_name=None, *, scope=None)`: both omitted clears all entries; hook only clears that hook across all scopes; scope only clears all hooks in that exact scope (including the empty scope when `scope=""`); both supplied clears exactly that pair. Legacy on-disk entries in the current `{hook_name: {sha8, ts, content_len}}` shape must remain readable as empty-scope entries. A migrated representation is allowed. The existing MAX_HOOKS_TRACKED bound must apply to total `(hook, scope)` entries, retaining the most recently emitted entries. Suppressed calls do not refresh timestamps.

An identical previous emission is suppressible only when ttl_seconds is positive and its age satisfies `0 <= now - previous_timestamp <= ttl_seconds`. Thus a clock rollback, expiry or nonpositive TTL emits and records the current emission. Keep disabled-mode and empty-content calls always emitting without changing state. Preserve fail-open behavior for malformed state or I/O failures. All test cache paths are temporary; do not modify a user's real hook state.

## Environment and checks

This is a new benchmark requirement against exact WizardErasmus commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`, not a claim of an upstream reported bug. Starting production files are unchanged at that commit. The checkout is partial; source identities are in SOURCE_MANIFEST.json. Remaining source may be fetched from that same commit. This task is limited to the Python behavior above; a full C++ build, live MCP service, external model call or deployment is unnecessary.

Run the provided standalone public checker with `python _benchmark/public_check.py --project .`. The original root conftest.py is preserved but assumes Windows, so the standalone checks do not load it. Existing relevant upstream tests are present as context. Private final checks exercise the same stated contract after the candidate is frozen.

# Native Codex usage: blocked repeat prerequisite

The actual-token Codex repeat is **pending**, because this environment does not expose saved native usage and cannot initialize a normal Codex CLI turn. Qwen's separately instrumented repetitions are complete.

The latest genuine preflight exited 1 after 7.683 seconds, with no thread event and no usage counters. It was rejected by the new gate. Authentication was already configured; a new login is not the demonstrated remedy.

## Evidence

- `preflight_capture_receipt.json`: exact normal command, version, exit, time and stdout/stderr hashes for the final real preflight.
- `preflight_native_usage_gate.json`: rejected measurement; every native count remains null.
- `measurement_status.json`: explicit status of Qwen and Codex actual-token repeats.
- `observations.json` and `initial_inspection.md`: earlier redacted diagnostics, retained as historical evidence before the final preflight.
- `gateway_inventory.json`: no alternate registered execution server was available.
- `installed_usage_schema_extract.json` and `ThreadTokenUsageUpdatedNotification.schema.json`: schema extracted from the installed binary without inference.
- `sources.json`: primary protocol/accounting references.
- `importer_validation.json`: 34 passing synthetic offline parser/accounting tests and exact tool/test/doc hashes; these are not model experiments.

The raw failed-preflight stdout/stderr are retained in the working experiment directory; only their hashes and safe diagnostic markers are published here. The metadata exports no credentials or conversation text.

See [the investigation](../../research/codex_native_usage_investigation_2026_11.md) and [native capture guide](../../research/codex_native_usage_import.md). A real successful native-counter preflight is required before a larger repeat is accepted.

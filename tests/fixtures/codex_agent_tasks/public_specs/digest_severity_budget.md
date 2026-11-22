# Prioritize severe late log signals within the digest display limit

The compact log digest currently keeps the first signal lines, so early build/pass chatter can crowd out a late failure. Change `summarize_log` signal selection, keeping its signature and all existing result fields.

Rank candidate signal lines by their strongest existing `_signal_flags` category: errors or failures first, warnings second, passes third, and build_or_test-only last. Within each priority retain source order. Return at most `max(0, max_signals)` distinct collapsed lines, in priority order followed by source order. Use the existing whitespace collapse and 220-character display cap; identical collapsed candidates appear once. For duplicates use the first occurrence for stable ordering. Candidates whose flags are all false are excluded.

Counts remain raw per-line category counts across the entire file, including repeated lines and categories that did not fit the display budget. Byte count, line count, SHA-256, head/tail, file mentions, nonexistent-file behavior and execution/timeout behavior remain as before. Continue processing the input as a stream; do not load the whole log into one string. The task changes diagnostic display selection, not the classification regexes.

## Environment and checks

This is a new benchmark requirement against exact WizardErasmus commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`, not a claim of an upstream reported bug. Starting production files are unchanged at that commit. The checkout is partial; source identities are in SOURCE_MANIFEST.json. Remaining source may be fetched from that same commit. This task is limited to the Python behavior above; a full C++ build, live MCP service, external model call or deployment is unnecessary.

Run the provided standalone public checker with `python _benchmark/public_check.py --project .`. The original root conftest.py is preserved but assumes Windows, so the standalone checks do not load it. Existing relevant upstream tests are present as context. Private final checks exercise the same stated contract after the candidate is frozen.

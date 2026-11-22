# Syntax-check every distinct MultiEdit file using the event working directory

Extend the syntax-check PostToolUse hook to handle all paths in a multi-file edit. Keep `_extract_file_path` compatible for existing callers and preserve supported extensions, the 200,000-byte size threshold, fail-open exit behavior and existing single-file validation helpers.

For Edit, Write and MultiEdit events, consider the top-level `file_path` (or `path` when file_path is not a nonempty string) first, then each dictionary in `tool_input.edits` in list order using that same key precedence. Ignore malformed items and non-string/empty candidates. Resolve relative candidates against a nonempty string `event.cwd`, otherwise the process cwd; absolute candidates remain absolute. Canonicalize with real-path resolution and validate each distinct canonical file only once, in first-seen order. Skip missing, oversized and unsupported files independently; one skipped or valid file must not prevent later invalid files from being checked.

If any validation errors occur, emit exactly one JSON object on stdout whose `additionalContext` contains one existing `<syntax-check>` section per invalid canonical file in first-seen order; each section must name the file basename and include that file's validator errors. A single invalid file retains the existing section format. If none are invalid, emit nothing. Keep exit status zero. If optional memory persistence is available, record each invalid canonical file once, using its resolved path; persistence failure must not block output. Do not execute edited Python source and do not write bytecode as a validation step.

## Environment and checks

This is a new benchmark requirement against exact WizardErasmus commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`, not a claim of an upstream reported bug. Starting production files are unchanged at that commit. The checkout is partial; source identities are in SOURCE_MANIFEST.json. Remaining source may be fetched from that same commit. This task is limited to the Python behavior above; a full C++ build, live MCP service, external model call or deployment is unnecessary.

Run the provided standalone public checker with `python _benchmark/public_check.py --project .`. The original root conftest.py is preserved but assumes Windows, so the standalone checks do not load it. Existing relevant upstream tests are present as context. Private final checks exercise the same stated contract after the candidate is frozen.

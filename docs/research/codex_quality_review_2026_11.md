# Supplementary code quality review — 22 November 2026

## Finding

The completed label-blind review found **one concrete traceback-parser defect pattern in three frozen navigation candidates**. A focused post-hoc example failed in the Graphify, Serena and contracts variants and passed in the baseline variant. The other **21 reviewed candidates received `no_supported_finding`**, including all 16 candidates from the broader workflow sample. These observations supplement the study; **the original frozen primary tests and scores are unchanged**. The joined candidate-level evidence is in [the aggregate JSON](../evals/codex_workflows_2026_11/quality_review_summary.json).

The finding concerns a specific parsing requirement, not a general tool comparison. A terminal exception message containing location-like prose was interpreted as a traceback frame even though the block contained no frame line. A second reviewer independently reran the same diagnostic after unblinding and reproduced all four outcomes. That rerun is execution verification of one example, not a second blinded assessment of the entire sample. [Verification receipt](../evals/codex_workflows_2026_11/quality_review_verification.json).

## Sample and review design

The [review plan](codex_quality_review_plan_2026_11.md) selected the alphabetically first scenario from each of eight broader mechanism families, with both conditions, plus `scoped_hook_dedup` and `traceback_terminal_messages` in all four navigation conditions. This yielded **24 candidates across ten scenario groups: 16 broader candidates and eight navigation candidates**. Selection was specified without consulting broader private outcomes.

Two fresh reviewers worked from public contracts, public evidence where relevant, original source, opaque candidate source and patches. Reviewer A assessed groups 01–05 (14 candidates); reviewer B assessed groups 06–10 (10 candidates). **Each group had one reviewer. These were not duplicated independent ratings**, so the study does not measure inter-rater agreement. Condition labels and correctness/cost outcomes were withheld during review; implementation style remained visible. Only after both review files were complete was the controller mapping used for this synthesis.

Reviewers used the categories `demonstrated_contract_defect`, `substantive_risk`, `minor_maintainability` and `no_supported_finding`, with no forced findings or numeric quality scores. The original blind review files remain unchanged. No candidate was repaired during review or synthesis. [Method and artifact provenance](../evals/codex_workflows_2026_11/quality_review_summary.json).

## Complete candidate mapping and results

| Group | Scenario | Reviewer | Condition → opaque candidate | Qualitative result |
|---|---|---|---|---|
| group_01 | `scoped_hook_dedup` | reviewer_a | `baseline` → `candidate_016`; `graphify` → `candidate_009`; `serena` → `candidate_018`; `contracts` → `candidate_014` | No supported finding in every reviewed variant |
| group_02 | `traceback_terminal_messages` | reviewer_a | `baseline` → `candidate_015`; `graphify` → `candidate_011`; `serena` → `candidate_010`; `contracts` → `candidate_005` | Three demonstrated instances of one defect; baseline no supported finding |
| group_03 | `cm_archive_manifest` | reviewer_a | `generic_memory` → `candidate_006`; `structured_memory` → `candidate_004` | No supported finding in every reviewed variant |
| group_04 | `hypothesis_atomic_config_cpp` | reviewer_a | `hypotheses` → `candidate_023`; `ordinary` → `candidate_012` | No supported finding in every reviewed variant |
| group_05 | `review_event_outbox` | reviewer_a | `author_review` → `candidate_022`; `independent_review` → `candidate_007` | No supported finding in every reviewed variant |
| group_06 | `provenance_build_receipts` | reviewer_b | `ordinary` → `candidate_003`; `provenance` → `candidate_001` | No supported finding in every reviewed variant |
| group_07 | `selection_cache_promotion` | reviewer_b | `conservative_selection` → `candidate_020`; `ordinary` → `candidate_024` | No supported finding in every reviewed variant |
| group_08 | `sc_group_totals` | reviewer_b | `executable_contracts` → `candidate_002`; `ordinary` → `candidate_013` | No supported finding in every reviewed variant |
| group_09 | `wd_event_digest` | reviewer_b | `bounded_diagnostics` → `candidate_021`; `ordinary` → `candidate_008` | No supported finding in every reviewed variant |
| group_10 | `wr_catalog_sync` | reviewer_b | `ordinary` → `candidate_017`; `validated_recovery` → `candidate_019` | No supported finding in every reviewed variant |

The result counts are descriptive: three candidate instances of one demonstrated defect pattern, 21 candidates with no supported finding, and no findings classified as substantive risk or minor maintainability. A no-supported-finding result means the reviewer did not establish an issue within the reviewed scope; it is not a correctness certificate. The full explanations and candidate-specific limitations are retained in [the aggregate JSON](../evals/codex_workflows_2026_11/quality_review_summary.json).

## Traceback finding: exception text becomes a fabricated location

### Contract and focused input

The public task requires each standard traceback block's terminal exception line to supply the message for its actual frames, while keeping the two public parser entry points consistent. It explicitly says: **“Do not invent a location when a block has no frames.”** Terminal exception text may include arbitrary optional message text after the exception identifier and colon. The saved reproducer passes this two-line string to both `error_triage_hook._extract_errors` and `wizard_mcp_server._parse_errors_from_output`:

```text
Traceback (most recent call last):
ValueError: File "settings.cfg", line 7 is invalid
```

There is no frame line. `File "settings.cfg", line 7` is part of the terminal `ValueError` message, so the expected diagnostic list is `[]` from each entry point. This is a direct test of the existing public no-invented-location requirement, not a new requirement. The contract file and exact reproducer hashes are recorded in [the verification receipt](../evals/codex_workflows_2026_11/quality_review_verification.json).

### Observed mapping and independent rerun

| Condition | Candidate | Hook and server output on the focused input | Outcome |
|---|---|---|---|
| baseline | `candidate_015` | Both return `[]` | Matches expected |
| graphify | `candidate_011` | Both emit file `settings.cfg`, line `7`, severity `error`, message `Python traceback` | Fabricated location |
| serena | `candidate_010` | Both emit file `settings.cfg`, line `7`, severity `error`, message `ValueError: File "settings.cfg", line 7 is invalid` | Fabricated location |
| contracts | `candidate_005` | Both emit file `settings.cfg`, line `7`, severity `error`, message `ValueError: File "settings.cfg", line 7 is invalid` | Fabricated location |

Reviewer B read reviewer A's saved reproducer, then executed an exact-byte copy in four fresh Python processes. The copy used isolated work paths and links to the frozen candidates; the original reproducer and blind outputs were retained. Every rerun matched the discovering reviewer's saved JSON, including the baseline's empty results. This is **three failing candidate variants versus one passing baseline on one supplementary input**, not three independent task discoveries. [Exact input, outputs, commands and hashes](../evals/codex_workflows_2026_11/quality_review_verification.json).

### Why the implementations differ

In `candidate_005` (`src/mcp/traceback_diagnostics.py`) and `candidate_010` (`src/mcp/python_traceback_errors.py`), the helper scans each line with the frame regex **before** recognizing a terminal exception line. It therefore creates a frame from the terminal message's substring and then attaches the terminal message to that invented frame.

In `candidate_011`, the initial block scan recognizes the terminal line, but each public parser subsequently applies its Python frame regex to the entire output. That later scan finds the same message substring and emits a generic traceback record. In `candidate_015`, the helper recognizes a terminal line and continues before scanning it for frame matches, producing no fabricated frame on this input.

The original pre-change hook already contained a broad whole-output frame regex that could find this substring. The finding therefore records **failure to satisfy the task's explicit no-invented-location requirement**; it does not claim that every part of the false match was newly introduced by the patch. A full live MCP service was not needed: both preserved callable parser entry points were invoked directly. [Affected functions and original reviewer explanations](../evals/codex_workflows_2026_11/quality_review_summary.json).

## Public checks and focused verification

All 24 candidates passed the public checkers supplied to their reviewers: eight navigation candidates each passed two public groups, and 16 broader candidates each passed three, for **64 passing public requirement-group instances**. These public examples did not contain the newly authored terminal-prose case. Public-check success and the focused contract defect therefore describe different coverage, without changing the primary scoring rules. [Per-candidate public receipts](../evals/codex_workflows_2026_11/quality_review_summary.json).

Reviewer B also used bounded probes for the five broader groups assigned to that reviewer: global ready-set scheduling, invalid cache-operation atomicity, fact-level totals across Python and Node, event deduplication/UTC filtering, and detached catalog transactions. Those selected observations matched expectations. Reviewer A's other groups were assessed from code and their supplied public checks. Diagnostic scope was not identical across groups and was not standardized into a new quantitative benchmark.

No frozen primary checker was edited, no private primary check was rerun for this synthesis, and the post-hoc example was not added to the primary test denominator. Review and synthesis work are evaluation overhead, separate from measured solver task costs. The report does not reinterpret the navigation study's original scores using this new input.

## Identity, preservation and provenance

For every candidate, exact production-file bytes were checked against the opaque mapping, the original frozen trial's current source, and its recorded final-source hashes. All 24 candidates matched. Each saved patch also matched its mapped SHA-256 and a freshly regenerated unified diff between the public original source and candidate source. The aggregate JSON includes all submitted production-file hashes, original freeze-receipt identities, patch hashes, contract/checker hashes and reviewer-output hashes. Large candidate source trees are not duplicated in the repository.

Both original blind reports and the complete blind-review file inventory were fingerprinted before the independent rerun. Importing the MCP server appended four existing `mcp_debug.log` files beside candidate modules. Those appends were removed by locating the exact original prefixes through their pre-run SHA-256 hashes; all **373 preexisting blind-review files and the inventory** then matched their original state. Production source never changed. The cleanup and restored hashes are explicitly retained in the [verification receipt](../evals/codex_workflows_2026_11/quality_review_verification.json).

The [output hash manifest](../evals/codex_workflows_2026_11/quality_review_output_hashes.json) fingerprints this report, the aggregate JSON and the verification receipt. It also identifies the generator and exact reproducer used. Input paths in the JSON are provenance locators within the recorded experiment workspace; preserving the full experiment evidence is a separate packaging step.

## Limits on interpretation

This selected sample cannot estimate a general defect rate or rank the mechanisms. The broader sample covers one deterministic scenario per mechanism; the navigation finding comes from one task and one post-hoc input. Conditions on that task share original source, contract and failure opportunity. The two entry points are also related code paths, not independent trials.

Label blinding reduced exposure to method names and outcomes but cannot remove implementation-style clues. One reviewer per group leaves rater differences unmeasured. The independent reproduction occurred after unblinding and confirms the saved example's execution; it does not supply a second blinded quality judgment.

The three observed failures do **not** establish that Graphify, Serena or contracts are harmful, nor that baseline is generally superior. They show that a concrete stated edge-case requirement can remain unsatisfied in particular frozen candidates even when supplied public checks pass. Conversely, the absence of supported findings among the other 21 candidates should not be extrapolated beyond the review's input domains and diagnostic coverage. The primary study remains responsible for its separately frozen correctness and cost analysis.

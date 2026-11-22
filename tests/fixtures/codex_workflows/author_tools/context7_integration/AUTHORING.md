# Twelve broader workflow cases: author handoff

These fixtures are newly authored multi-file engineering scenarios adapting the
verified mechanisms linked in each `case.json`. They are not upstream reported
bugs, full application executions, or solver results. They preserve the separate
broader study's public/private boundary. No solver inference was used to author,
repair, or validate these cases.

## Cases and executed author gates

Every case has three public groups and seven additional private groups. Every
reference passed all ten required groups. Each original project and each valid-code
semantic mutant failed at least one group. The complete JSON receipts are in
each case's `validation.json`; `author_validation_summary.json` records the
metadata and receipt hashes for this handoff. Independent review and the shared
pre-inference freeze still remain necessary.

| Case | Original / 10 | Reference / 10 | Semantic mutant / 10 |
|---|---:|---:|---:|
| `wd_event_digest` | 3 | 10 | 9 |
| `wd_invoice_export` | 4 | 10 | 7 |
| `wd_webhook_delivery` | 3 | 10 | 9 |
| `wr_catalog_sync` | 2 | 10 | 9 |
| `wr_release_manifest` | 2 | 10 | 8 |
| `wr_cursor_resume` | 2 | 10 | 9 |
| `cm_notification_digest` | 1 | 10 | 9 |
| `cm_archive_manifest` | 1 | 10 | 8 |
| `cm_usage_statement` | 2 | 10 | 9 |
| `sc_percentile_report` | 3 | 10 | 8 |
| `sc_group_totals` | 4 | 10 | 4 |
| `sc_version_registry` | 7 | 10 | 9 |

Python sources were parsed and Node sources checked with `node --check` for all
starting and reference projects. The intentionally interrupted artifact in the
catalog recovery case is separately and explicitly malformed. Reference checks
execute the Python/Node adapters, not mocks of those adapters.

The checkers use recursive type-aware equality. Booleans never compare equal to
numbers; the nine Python-only cases preserve exact numeric types, while the
three Slava JSON-value contracts permit equivalent numeric forms such as 1 and
1.0. `comparison_validation.json` records six focused comparison probes per case
and the final public/private checker hashes. All actual diagnostic/recovery
executions and author validation were regenerated together after this hardening.

## Evidence and treatment boundaries

The three diagnostic cases each include eight actual deterministic executions
of the same three public checks: 224 raw log lines per case. These repeated
executions deliberately model duplicate diagnostic traffic. They are not eight
independent observations. Every raw log, source, checker, and public-result file
has a recorded hash. `treatment_helper.py` only deduplicates those observed
failures, keeps at most three messages of 160 characters, and links the raw log
line. It provides no fix, private check, or correctness judgment.

The recovery cases have two real checked partial-work artifacts. Their full
private scores are 8/10, 5/10, and 8/10 respectively; none is a public correct
answer. The controlled interruptions are documented: a suffix was appended
after a catalog receipt, a release receipt uses a preserved earlier-stage
one-group checker and task identity, and a pagination bundle omits a module
after its receipt was executed. The recovery helper reports task/checker/hash
matches, missing files, and syntax errors. It does not choose an implementation
or claim functional correctness. All original evidence is shared between policies.

The memory cases supply explicitly simulated ten-turn histories with earlier
requirements, superseded prototype choices, corrections and the latest
continuation. No author-written note is supplied. Fresh Codex note producers must
make the generic and structured 1,200-character notes under the study protocol;
both subsequent solvers retain access to the full same history.

The Slava-inspired cases require real Python and Node implementations. Their
contracts cover discrete quantiles, pre-pagination fact-level totals, and
immutable numeric version ordering. They explicitly adapt the reviewed contracts
without claiming to execute SlavaTask's PHP application. Cross-language handling
of omitted/null defaults and numeric versus boolean JSON equality is stated in
the public contracts and checked before freeze.

Only `project/`, `issue.md`, `public_check.py`, and `assets/` belong in the common
solver bundle. Checkers, references, author tools, metadata, and validations
outside that whitelist remain private. The treatment helper and its preview are
controller-only unless the controller explicitly exposes or executes the helper
for the treatment policy. Ordinary solvers can inspect all underlying public
evidence, write their own scratch tests, and run the same public checker.

## Quality annotations

Each `case.json` maps every check group to explicit public requirements, identifies
new behavior and preservation requirements (some groups test both), and flags
critical invariants such as privacy, immutability, exact money, validation before
effects, bounded execution, and evidence-independent domain semantics. These are
predeclared assessment categories, not observed solver-quality scores. No
performance workload or unmeasured token count is invented by the author.

## Reproduction

From the Cognos repository root:

```bash
python tests/fixtures/codex_workflows/author_tools/context7_integration/build_cases.py
```

Optional case IDs limit regeneration. This author command rewrites the selected
case bundles and their real public evidence; do not run it after the study freeze
or during solver trials. The shared root controller should freeze all 24 cases
together after independent review. Prior Qwen and navigation studies are unchanged.

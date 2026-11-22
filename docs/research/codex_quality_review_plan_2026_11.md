# Supplementary blind patch review plan

Prepared on 2026-11-22 while broader paired solvers are still running and before
any broader private assessment. This is supplementary qualitative review; it
does not alter the frozen tests, primary scoring or submitted source.

Review the alphabetically first scenario in each of the eight broader mechanism
families, with both final policies. This deterministic sample is chosen without
private outcomes. For the completed navigation repetition, also review
`scoped_hook_dedup` and `traceback_terminal_messages` in all four conditions:
24 candidate patches across ten scenario groups in total. Those two navigation
tasks exercise persistent state and a shared parsing interface respectively.
All four navigation conditions already have the same executed score.

Fresh reviewers receive opaque candidate identifiers, public task contracts,
original public evidence where needed, source and diffs. They do not receive
condition names, solver self-evaluations, experiment ledgers, private checks,
reference solutions, scores, time or token measurements. Reviewers may infer
some coding style, so this is label blinding, not guaranteed complete blinding.
Authors, fixture reviewers and solvers do not review their own outputs.

Review starts after all broader candidates are frozen. Primary correctness
assessment is reported separately. Reviewers identify concrete contract or
maintainability findings, give affected files/functions, explain an observed
failure or plausible risk, and distinguish demonstrated defects from concerns.
Use severity categories `demonstrated_contract_defect`, `substantive_risk`,
`minor_maintainability`, or `no_supported_finding`; do not force a finding or
invent a weighted quality score. Small focused diagnostic reproducers can be
retained as supplementary evidence without changing frozen candidate source.

A newly discovered case is explicitly post-hoc and cannot be added to the
primary test score. Report the selected sample and its limitations; findings
must not be extrapolated to all tasks or treated as independent repeated trials.
Review-only model time and tool use are evaluation overhead, separate from the
solver's measured task cost.

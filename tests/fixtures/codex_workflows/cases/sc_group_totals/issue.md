# Align grouped totals and pagination

Task id: `sc_group_totals`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: Python engine.run_query and Node engine.runQuery back query.py/query.mjs JSON adapters. Input rows contain ASCII-string team and integer value in [-1000000,1000000], with at most 100 rows. Optional request.minimum filters underlying facts by value>=minimum before grouping.
- R2: Return groups sorted by team, each {team,count,sum,average}. Count every retained fact including duplicates; average=sum/count. Pagination request.offset (default0) and limit (default100) slices these sorted groups. Include total_groups before pagination.
- R3: Return totals={count,sum,average} over ALL retained underlying facts before pagination. Compute the weighted fact-level average, never an unweighted mean of group means or a summary of the visible page. Empty facts has count=0,sum=0,average=null.
- R4: offset and limit must be nonnegative integer-valued JSON numbers, excluding booleans and null; their defaults apply only when absent. minimum is null or an integer-valued JSON number, excluding booleans (1.0 and 1 are the same numeric value). Invalid values produce {error:'invalid_request'} at both CLI boundaries. limit=0 or an offset past the end yields no visible groups but preserves totals and total_groups.
- R5: Both backends must agree with the defined values. Permuting facts leaves output unchanged, and Python core must preserve its input payload. No extra packages/services; this is a Python/Node adaptation of the reviewed SlavaTask pagination/aggregate contract issue.

## Scope and checks

Allowed production edits: `query.py`, `query.mjs`, `engine.py`, `engine.mjs`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

The Python and Node implementations are equally required. This is explicitly a small Python/JavaScript adaptation of reviewed SlavaTask contracts; it does not execute its PHP application or a DuckDB service.

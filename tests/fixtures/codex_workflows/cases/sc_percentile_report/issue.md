# Align grouped percentile backends

Task id: `sc_percentile_report`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: Implement the same run_query(payload) in engine.py and runQuery(payload) in engine.mjs, used by query.py/query.mjs JSON stdin/stdout adapters. payload has rows of {group,value} and optional request. Group keys are ASCII strings; values are integers in [-1000000,1000000] or null; at most 100 rows.
- R2: request.percentile defaults to 50 only when absent and must be an integer-valued JSON number in {25,50,75,100}; booleans and null are invalid (50.0 is the same numeric value as 50). Use nearest rank ceil(n*p/100), one-based, on sorted non-null group values. Thus the median of two values is the lower value; do not interpolate or average middle values.
- R3: Return {groups:[{key,count,value}]} sorted by key. count is the number of non-null retained values. A group with only null values remains with count=0,value=null when no filter excludes its rows. Empty input produces groups=[]. Duplicates count separately.
- R4: Optional request.minimum is null or an integer-valued JSON number, excluding booleans. Apply value>=minimum before grouping when minimum is non-null; null row values are then excluded too. Invalid request values produce {error:'invalid_request'} at both CLI boundaries (the Python core may raise ValueError).
- R5: Both backends must satisfy the contract, not merely agree with each other. Row permutation leaves results unchanged; Python core must not mutate its payload. Only standard Python/Node libraries; this is an adapted contract exercise, not the SlavaTask PHP application.

## Scope and checks

Allowed production edits: `query.py`, `query.mjs`, `engine.py`, `engine.mjs`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

The Python and Node implementations are equally required. This is explicitly a small Python/JavaScript adaptation of reviewed SlavaTask contracts; it does not execute its PHP application or a DuckDB service.

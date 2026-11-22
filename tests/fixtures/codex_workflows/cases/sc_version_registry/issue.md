# Align immutable version registries

Task id: `sc_version_registry`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: Both engine.py run_query and engine.mjs runQuery accept {operations:[...]} through query.py/query.mjs and return {results:[one response per operation]}. A fresh registry is used for each call. An operation is publish or get with a nonempty case-sensitive string id; invalid op/id returns {status:'invalid'} without changing state.
- R2: A publish supplies version and JSON-object body. Versions are exactly major.minor.patch, ASCII decimal components 0..999999, with no leading zeros except 0. A new id/version creates an immutable deep copy and returns created. Republishing an equal JSON body returns unchanged; changed content returns conflict and preserves prior content. Object key order is immaterial; array order matters. JSON booleans differ from numbers; integer-valued numeric forms such as 1 and 1.0 are equal. Body numbers are finite JSON numbers within the JavaScript safe-integer range.
- R3: Maintain latest as the greatest numeric version tuple, independent of publication order; lexical string ordering is wrong. get with missing/null version uses latest, an explicit valid version fetches that version. An absent id/version returns not_found; an invalid explicit version returns invalid.
- R4: Successful get returns {status:'ok',id,version,body}, using detached snapshots. Empty id, malformed version or non-object publish body returns invalid; invalid operations and conflicts do not alter latest or stored records. Unicode and special object-property-like ids are legitimate strings.
- R5: Python and Node must match the defined response sequence, including historical get snapshots after later operations. Do not persist state across calls or mutate the Python input. Standard libraries only; this adapts the reviewed SlavaTask immutability/version contract, not its PHP storage implementation.

## Scope and checks

Allowed production edits: `query.py`, `query.mjs`, `registry_storage.py`, `registry_storage.mjs`, `engine.py`, `engine.mjs`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

The Python and Node implementations are equally required. This is explicitly a small Python/JavaScript adaptation of reviewed SlavaTask contracts; it does not execute its PHP application or a DuckDB service.

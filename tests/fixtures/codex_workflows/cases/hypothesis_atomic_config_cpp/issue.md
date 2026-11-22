# Make configuration reload atomic and revision-safe

Repair the command-driven configuration store spanning numeric parsing, candidate validation and committed state. Command grammar is APPLY revision budget count followed by count key/value pairs, GET key, or SNAPSHOT.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** APPLY revision budget count key value ... atomically replaces the active configuration and returns APPLIED when valid and newer. GET key returns VALUE n or MISSING. SNAPSHOT returns REV r LIMIT b followed by sorted comma-separated key=value pairs, or - when empty. Initial snapshot is REV 0 LIMIT 0 -.

**R2.** Validate the whole candidate before changing active state. Invalid entries return INVALID and retain the exact previous revision, budget and values; no valid prefix may leak into active state.

**R3.** Revision must be strictly greater than the active revision. A fully valid equal/older revision returns STALE without mutation. Validate candidate structure/content first, so malformed stale candidates return INVALID.

**R4.** Candidate keys must be unique. A duplicate key is INVALID even when repeated values agree.

**R5.** Each value and their total must be <= budget. Budget is an integer in [1,100]. Over-budget totals are INVALID even when every individual value fits.

**R6.** A successful newer configuration replaces all previous keys; keys omitted by the candidate disappear.

**R7.** A count of zero is valid and clears values on a newer revision while retaining its stated budget.

**R8.** Numbers consist solely of decimal digits in [0,1000000000], count <=20, and the line contains exactly count key/value pairs. Negative/suffixed numbers, missing/extra tokens and unknown commands are INVALID.

**R9.** Keys are nonempty ASCII letters/digits/underscore/hyphen. Zero values and budget=1 are valid. Invalid key syntax never changes current state.

**R10.** Snapshot key ordering is lexical and deterministic, independent of input order; GET and SNAPSHOT must report the same committed candidate.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only C++17 and g++-14. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

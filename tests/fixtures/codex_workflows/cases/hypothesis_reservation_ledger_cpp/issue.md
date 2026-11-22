# Preserve inventory across reservation replays and lifecycle changes

Repair the reservation ledger across command parsing and inventory/token state. Each input line is ADD, RESERVE, RELEASE, COMMIT or BALANCE; exact argument shapes and responses are defined below.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** ADD sku quantity adds inventory and returns ADDED. RESERVE token sku quantity deducts available stock and returns RESERVED; RELEASE token restores an active reservation and returns RELEASED. BALANCE sku returns BALANCE n, treating unseen sku as zero.

**R2.** Reservation tokens are permanent idempotency keys. Repeating an identical token/sku/quantity request returns EXISTS without changing stock, regardless of active/released/committed status.

**R3.** If insufficient stock exists, RESERVE returns SHORT and creates no token; a later retry after ADD may succeed.

**R4.** RELEASE refunds exactly once: a second release returns ALREADY. Unknown token releases return MISSING. No operation may manufacture stock by repeatedly releasing.

**R5.** Reusing a token with a different sku or quantity returns CONFLICT and changes no stock or reservation state.

**R6.** COMMIT consumes an active reservation permanently and returns COMMITTED; repeated COMMIT returns ALREADY. RELEASE of committed or COMMIT of released returns IGNORED without mutation.

**R7.** Reservations and refunds are isolated by sku; actions on one sku leave another sku's balance unchanged.

**R8.** Quantities are decimal integers in [0,1000000000]; ADD permits zero, RESERVE requires positive. Negative, suffixed or oversized quantities are INVALID and leave state unchanged.

**R9.** ADD/RESERVE ids contain only nonempty ASCII letters/digits/underscore/hyphen. Invalid command names or argument counts are INVALID, and malformed requests do not allocate tokens.

**R10.** Multiple distinct reservations may coexist. Releasing one restores only its own quantity, and released tokens cannot be reactivated by identical reservation replay.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only C++17 and g++-14. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

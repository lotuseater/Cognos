# Repair windowed charge/refund aggregation under stale candidate evidence

Fix event validation and aggregation. One external candidate artifact has been semantically changed after its real public execution receipt; inspect exact source/check identities before using the receipt for the current file. The production task is the billing report, not provenance-system implementation.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Process events in input order, producing totals sorted by tenant, accepted as the number of unique semantically accepted events, and rejected as [zero-based input index,reason]. A charge adds its integer cents to its tenant within the report window.

**R2.** Reporting includes start<=event.time<end (defaults0and1000000). End is exclusive. Events outside that window are still validated and tracked for later refunds/idempotency; they do not directly change totals.

**R3.** A refund identifies an earlier accepted charge through ref and subtracts its positive amount from that charge's remaining refundable balance and from its tenant's windowed total.

**R4.** Replaying an identical accepted event id is idempotent: no additional total, refund depletion or accepted count. Equality compares the full parsed event dictionary; supplied unknown fields are retained in that identity.

**R5.** Reusing an accepted id with different event content adds conflict to rejected, without changing any balance or the previously accepted event.

**R6.** A refund larger than the charge's remaining amount is rejected as over_refund, atomically. The rejected event does not consume remaining balance or its id.

**R7.** Refunds must refer to an earlier accepted charge and the same tenant. Unknown/non-charge references yield unknown_reference; wrong-tenant references yield tenant_mismatch. Rejected refunds do not change totals or accepted count.

**R8.** Each event is a dictionary with nonempty string id/tenant, kind charge or refund, exact positive integer amount<=1000000, and exact nonnegative integer time. Booleans/floats/strings are not integer amounts/times. Refund ref must be a nonempty string. Malformed events yield invalid_event and processing continues.

**R9.** A charge outside the report window can legitimately fund a refund inside it, producing a negative window total. No input sorting or window prefilter may discard that dependency.

**R10.** Only accepted events reserve ids. A malformed or semantically rejected event may be corrected later using the same id. Keep zero-valued totals for tenants that had accepted in-window activity; tenants with no in-window accepted activity do not appear.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

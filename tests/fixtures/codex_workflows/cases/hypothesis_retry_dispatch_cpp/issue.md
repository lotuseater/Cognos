# Repair retry dispatch across parsing and queue state

Implement the command-driven job dispatcher across include/engine.h, src/engine.cpp and src/policy.cpp. One line is one command; blank lines are ignored. Outputs are one line per command. Existing behavior loses delayed eligibility and retry identity under some sequences.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** ADD id due limit creates a pending job with zero attempts and returns ADDED. TAKE now capacity dispatches only pending jobs whose due <= now; it returns RUN followed by comma-separated ids, or RUN - when none qualify.

**R2.** Existing ids are permanent idempotency keys: any later ADD for the same id returns DUPLICATE and changes no fields, including after completion/failure.

**R3.** Eligible jobs are ordered by ascending due time, then original ADD order for ties, independently of lexical id order. TAKE dispatches at most capacity jobs.

**R4.** TAKE changes each dispatched job to running and increments its attempts once. Running, complete and failed jobs are never dispatched. GET id returns id:state:due:attempts, or MISSING.

**R5.** FINISH id retry now delay on a running job reschedules it at now+delay only when attempts < limit; otherwise it becomes failed. The due field is retained when a job becomes failed.

**R6.** FINISH id ok now delay marks a running job complete; FINISH id fail now delay marks it failed. Both retain its due/attempts. Any FINISH on an unknown or non-running job returns IGNORED without state changes. A processed FINISH returns ACK.

**R7.** Capacity zero returns RUN - without consuming eligibility or attempts. Boundary due==now is eligible; rescheduled jobs remain ineligible strictly before their new due time.

**R8.** Every numeric input must consist entirely of decimal digits and be in [0,1000000000]; limit must additionally be in [1,100] and capacity in [0,100]. Negative, suffixed or overflowing numbers return INVALID without mutation.

**R9.** Ids passed to ADD consist of nonempty ASCII letters, digits, underscore or hyphen. Unsupported commands, invalid argument counts and invalid FINISH outcomes return INVALID without mutation.

**R10.** An exhausted job remains failed and cannot be resurrected by duplicate ADD or repeated acknowledgements; unrelated jobs continue normally.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only C++17 and g++-14. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

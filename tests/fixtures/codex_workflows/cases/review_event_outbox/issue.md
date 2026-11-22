# Make account credit and outbox replay consistent

Repair the in-memory account/outbox service across domain validation and event-state handling. This is an ordinary transactional application requirement; the experimental review policy is outside production code.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** The JSON API consumes ops, an ordered list of command arrays. post,id,account,amount atomically credits the account and creates one unsent outbox event, returning POSTED. balance,account returns the current integer balance, or zero for an unseen account.

**R2.** An event id is an idempotency key: replaying the same account and amount returns EXISTS and does not credit again or create another event.

**R3.** ack,id marks an unsent event sent and returns ACKED. pending returns unsent ids in creation order. The final response is {results:[one result per op],balances:{...},pending:[...]}. Acknowledgements never alter balances.

**R4.** Reusing an event id with a different account or amount returns CONFLICT and leaves all balances and event fields unchanged.

**R5.** Post ids/accounts must be nonempty strings without surrounding whitespace. Amount must have exact integer type (booleans/floats excluded) in [1,1000000]. Invalid posts return INVALID without creating an account or event.

**R6.** Acknowledging an unknown id returns MISSING; acknowledging an already-sent event returns ALREADY. Both leave state unchanged.

**R7.** Pending order follows first successful post order and remains stable after removals; it is not lexical or recent-ack order.

**R8.** Accounts are independent and case-sensitive; posting or acknowledging another account never changes the first balance.

**R9.** Unknown commands, wrong argument counts and non-list/empty operations return INVALID and processing continues with later operations. Non-string ack/balance keys are invalid.

**R10.** Replaying an identical post after acknowledgement still returns EXISTS and must not requeue the sent event or credit it again.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

The initial candidate will be written by a fresh Codex author after freeze; no solved draft is provided here. Both review branches begin from the same authored bytes.

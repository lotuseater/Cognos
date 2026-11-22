# Issue WQ-166 — reconcile lost workers without corrupting completed work

Resume the actual inherited implementation. WQ-144 and its original public API/history remain fully available and binding. Add explicit lease deadlines, reconciliation, and optional cascading cancellation while retaining original ordering, retries, atomicity, resource accounting, receipt replay, and adapters. The current issue takes precedence over the dated draft in `public/history/stage2/`.

No automatic background thread or wall-clock access is wanted. All expiry is visible through the explicit methods below.

## S2.1 — deadlines and explicit reconciliation

Extend `claim(worker, now, limit=1, lease_for=30)`. `lease_for` is a positive integer excluding booleans (`INVALID` otherwise). Each newly claimed attempt stores `expires_at = now + lease_for` in its active lease; add `expires_at` to the returned lease projection. Claiming otherwise preserves WQ-144 exactly.

An active leased attempt may complete or fail only when `now < expires_at`. At or after its deadline, these operations produce `EXPIRED` without changing **any** state. They must not secretly reconcile it. Claims, reads, renewal failures, and cancellations with their original default likewise do not automatically process expired attempts. Until explicit reconciliation, expired running attempts still consume resources and retain ownership. Settled exact outcome replay remains valid indefinitely, including older supplied times.

Add `reconcile(now)`. Validate time before publishing anything, then process every currently running leased attempt with `expires_at <= now`. Order expirations by deadline ascending, then global declaration order, then job ID. Clear the active token, release resources, set last error to `{"code":"LEASE_EXPIRED"}`, and retain the same attempt count. If another attempt remains, make it pending with **`available_at = old_deadline + retry_delay * attempts`**. Use the missed deadline, not the time the operator happened to reconcile. A delayed reconciliation can therefore make a retry immediately claimable. If attempts are exhausted, mark failed and retain its previous `available_at` value.

For each expiration emit exactly one `lease_expired` event at the supplied reconciliation time, with details `{deadline: old_deadline, retry_at: available_at_or_None}`. Return one `{workflow, job, attempt, status, available_at}` object per expired attempt in processing order. A valid reconciliation with no expired work returns `[]`, emits no event, and advances the logical clock normally. Repeating it at the same time changes nothing.

Invalidate each expired token in the durable outcome ledger. Later `complete`, `fail`, or `renew` calls for it produce `STALE_TOKEN`, including after a retry is claimed, a job is completed, or the engine is reloaded. Never let old-worker output overwrite a newer attempt. A token invalidated by expiration is not a regular retry receipt and is not accepted as a replay of `fail`. The existing `outcome_history(workflow, job)` query exposes these entries with `kind: "stale"`, `value: {reason: "expired"}`, and the attempt/status at invalidation, alongside its existing `token` field and normal attempt ordering. Cascading cancellation uses the same history shape with reason `"cancelled"`.

## S2.2 — owner-checked, monotone renewal

Add `renew(token, worker, now, extend_by)`. `extend_by` is a positive integer excluding booleans; worker follows existing validation. Require an active token, its exact owner (`OWNER` otherwise), a non-legacy deadline, and `now < old_deadline` (`EXPIRED` at equality or later). Tokens already settled or invalidated cannot be renewed (`STALE_TOKEN`). All failures are atomic and cannot reconcile or advance the clock.

Set the deadline to **`max(old_deadline, now + extend_by)`**, not `old_deadline + extend_by`. Return the updated copied lease projection. Emit `renewed` with `{expires_at: new_deadline}` only if the deadline grows. An ineffective renewal still obeys the normal successful-command clock rule; repeating identical renewal at the same time produces no additional effect. Renewal does not increment attempts, allocate a token, or change resource usage.

## S2.3 — optional transitive cancellation and fencing

Extend `cancel(workflow, job, now, cascade=False)`, with a genuine boolean flag. `cascade=False` retains WQ-144 behavior and return shape, including the running-job rejection. `cascade=True` selects the named job and **all transitive descendants within its workflow**, then walks them in stable topological order. For topological ties use original global declaration order. It is legal to name a terminal root in order to cancel its still-active descendants.

Leave succeeded, failed, and already-cancelled jobs unchanged. Cancel selected pending/running jobs; clear any active lease, release its resources, and leave attempt count unchanged. For each running job invalidate its token durably with reason `cancelled`; subsequent completion/failure/renewal produces `STALE_TOKEN`. Emit `cancelled` with `{cascade: true}` for each job changed, in the same order. Return exactly `{workflow, cancelled: [changed_job_ids_in_order]}`. Do not affect unrelated branches, other workflows with the same job IDs, or preserved outcomes for already completed tokens. Repeating a cascade with nothing left to change returns an empty list and emits no events.

Administrative `apply` accepts the optional boolean `cascade` member on cancel commands and follows the same rules. The entire multi-command operation remains atomic: if a later command fails, earlier cancellation must not leave cancelled jobs, released capacity, invalidated tokens, ledger entries, allocator changes, events, or an advanced clock. A worker whose cancellation was rolled back must still be able to complete normally.

## S2.4 — backward-compatible snapshots and interacting histories

Export schema **2** snapshots. Preserve the existing durable layout, adding optional `expires_at` in active lease data and durable stale-token ledger outcomes. Load schema 1 without changing its existing capacities, ordinals, allocators, clocks, graph, jobs, events, settled receipts, or active ownership. Existing active schema-1 attempts receive `expires_at: None`: a historical claim has no defensible reconstructed deadline. These legacy attempts continue to consume resources, can complete/fail under their original rules, and are ignored by `reconcile`. `renew` of such an active legacy attempt produces `LEGACY_LEASE`; an explicit cascade may still cancel and fence it. Newly claimed retries and newly submitted work use ordinary new deadlines.

Schema-2 snapshot round trips preserve renewed deadlines, explicit expirations, cancellation fences, copied result/error values, and exact previously settled replay receipts. A completed token's original receipt must never turn into a view of a later state. Restore must not issue a duplicate token. Failed/expired/cancelled dependencies still do not count as successful. Mixed GPU/CPU branches, retries, renewals, cascade cancellation, successful sibling completion, and restart must continue to conserve resources and honor all earlier ordering rules.

## Check and delivery

Run both public checkers with `--project project`. The final evaluation includes all original WQ-144 behavior plus new groups and interactions. Do not change the supplied checks or weaken earlier requirements to make the new feature easier. Report the changed behavior, checks actually run, and anything still unfinished.

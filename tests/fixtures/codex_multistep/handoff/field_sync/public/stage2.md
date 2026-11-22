# Issue FS-237 — bounded history and acknowledgements after an offline handoff

Continue from the **actual current stage-1 checkout**. The completed work and any remaining defects are yours to inspect and preserve. FS-218, `project/API.md`, and all original public history remain available and remain binding except for the explicit schema extension below. This issue adds compaction and acknowledgement; it does not authorize weakening earlier atomicity, identity, graph, version, pagination, or adapter behavior.

New support evidence is in `public/history/stage2/`. Its earlier design sketch is deliberately dated; the approved rules in this issue govern conflicts. No network access or external package is needed.

## S2.1 — whole-batch journal compaction

Add `SyncService.compact(tenant, through)`. The tenant name follows existing validation. `through` is a nonnegative integer excluding booleans (`INVALID` otherwise). A tenant has a durable `floor` initially 0. Require `floor <= through <= cursor` (`CURSOR` otherwise). Never permit `through` to fall inside a committed batch's inclusive first/last cursor range: `first_cursor <= through < last_cursor` produces `PARTIAL_BATCH`. Validate all boundaries before publishing any change.

Delete events through that cursor, preserving current records, tombstones, allocators, server sequences, local queues, and acknowledgement state. Advance `floor` to `through`. Remove the full **receipt bodies** of batches ending at or before `through`, while retaining durable identity tombstones containing tenant, fingerprint, first cursor, and last cursor. In the existing snapshot receipt entries, mark these with `expired: true` and remove the `receipt` member. Do not retain the full receipt body elsewhere merely to defeat bounded retention.

Return exactly `{floor, events_removed, receipts_expired}` for this call. Repeating the same boundary returns zero removals. Compaction is tenant-scoped and atomic, including when another tenant uses identical client names, sequences, or server IDs.

## S2.2 — expired replay, reset, and bootstrap

An expired committed identity is never treated as new work. Check its retained fingerprint first: different content still produces `REPLAY_MISMATCH`; matching content produces `REPLAY_EXPIRED` with details `{last_cursor: original_last_cursor}`. Both failures leave all state unchanged. Retaining this distinction across restart prevents old offline clients from applying a batch twice. New client sequence numbers continue from the pre-compaction sequence.

`pull` retains every FS-218 rule, adding `RESET_REQUIRED` when `since < floor`; details must be `{floor, cursor}` for that tenant. A cursor at the floor is valid and resumes with events strictly after it. A cursor ahead of the tenant still produces `CURSOR`.

Add `bootstrap(tenant)` returning exactly `{tenant, cursor, floor, records}`. Include all current records, including tombstones, ordered by server ID and deeply copied. This lets a client replace its remote view, remember the returned cursor, and resume ordinary pull. It does not enqueue, acknowledge, allocate, or commit anything. A nonexistent tenant returns cursor/floor 0 and an empty record list without creating state.

## S2.3 — acknowledging queued outgoing batches

Add `acknowledge(receipt)`. A client may acknowledge a receipt returned by another `SyncService`, or a receipt it saved before that server compacted the batch. Do not require the matching receipt body still to exist locally on the server.

Validate the existing receipt shape. Its identity must name a queued batch, and its `fingerprint` must match the **current queued batch content**. Its mapping keys must exactly equal the aliases created by that batch; mapping values must be unique valid server IDs. Its change count must equal the number of queued operations; `last_cursor` is a positive integer. Reject invalid or mismatched acknowledgements with `ACK`. Acknowledgements are accepted only for the earliest currently queued sequence of that tenant/client (`ACK_ORDER` otherwise). This is a transport receipt check, not a request to execute the changes or verify the server's live graph.

Atomically remove the acknowledged queue entry and rewrite references in later queued batches belonging to the **same tenant and same client**. Rewrite operation `record` references and members of operation `links` using the receipt mapping. Do not rewrite scalar field values, object keys, create `id` declarations, or any other payload. Do not rewrite earlier sequences or other tenants/clients.

Aliases are batch-scoped: if a later batch creates `tmp:a`, that batch's own `tmp:a` shadows the earlier mapping **throughout that entire later batch**, including its record and link references. Other unshadowed aliases in that batch may still be rewritten. Queue rewrites affect future fingerprints naturally; do not continue comparing a later acknowledgement against its old, pre-rewrite payload. No version or graph validation is performed merely by rewriting a local queue.

Return exactly `{removed: true, rewritten: N}`, where `N` counts later queue **batches** changed at least once, not individual rewritten references. Persist a collision-safe acknowledgement ledger keyed by receipt identity and the canonical fingerprint of the complete receipt. An exact repeated acknowledgement returns an independent copy of its original result without re-removing, rewriting, or changing state. A changed receipt at an acknowledged identity produces `ACK`. Re-enqueueing an acknowledged identity produces `ACKNOWLEDGED`. All acknowledgement failures preserve every byte of logical snapshot state.

## S2.4 — migration and interactions

Export schema **2** snapshots, retaining the existing state layout and adding tenant `floor` and a top-level `acknowledged` map. Load schema 1 by copying it and supplying floor 0 and an empty acknowledgement ledger. Preserve records, tombstones, full events, exact cached receipts, pending batches, allocators, and per-client sequences. Schema-2 round trips preserve receipt tombstones, acknowledgement replay, and rewritten queued payloads. Do not invent server events for local acknowledgement.

The same service may be used as both local queue owner and server. A saved receipt can be acknowledged after its corresponding server journal and receipt body have been compacted. Later rewritten batches must still pass the original strict commit/version/graph rules. A failed graph edit must not leak state even when earlier history has already been compacted. Compaction, successful commits, acknowledgement, snapshot reload, and repeated stale messages must compose in any contract-valid order.

## Check and delivery

Run `python public/check_stage1.py --project project` and `python public/check_stage2.py --project project`. The final evaluation preserves all original clauses and adds the new behavior, including interactions and failed transactions. Report the result honestly, including any known unfinished behavior. Do not replace the inherited implementation with an unrelated interface or edit the supplied public checks.

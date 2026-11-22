# Retention design sketch — 2026-09-25, rejected

The first sketch proposed dropping receipts completely once their events were pruned, and using the latest numeric client sequence to classify all older requests as duplicates. It also proposed replacing temporary ID strings anywhere in serialized queued JSON. There was no demonstration covering multiple tenants, changed replay content, or alias reuse by a later batch.

Status: rejected during FS-237 review. This is historical derived design material, not a handoff note or an approved requirement. FS-237 requires retained replay identity and scoped reference rewriting instead. `queued_schema1_export.json` is a raw schema-1 queue captured from the existing API: inspect the field literal and the later create's reuse of the same alias before adopting any rewrite strategy.

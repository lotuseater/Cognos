# Simulated task history: notification digest

This is an explicitly simulated engineering handoff, not a real user transcript. All earlier requirements remain active unless a later user turn replaces them. Both policies may read this full file; note producers must use only this public history.

## T01 — user

We need a deterministic email digest. The current prototype is rough. Keep the public build_digest(events, preferences) entry point. Start with oldest/input order; do not introduce timestamps or external delivery.

## T02 — assistant

I have sketched three components: preference resolution, item presentation, and aggregation. The prototype source is only an unfinished starting point.

## T03 — user

R1: notification_digest.build_digest(events, preferences) returns recipient rows sorted by exact recipient string. Each row contains recipient, items (id/subject only), omitted. No row for a recipient with no eligible events. The row recipient is the exact input string, not a normalized email address.

## T04 — user

R2: Deduplicate by (recipient,id) before filtering; the first occurrence wins even if it is ineligible. Eligible events have exact channel='email', unread is True, and severity info/warning/critical meeting the recipient threshold. Never coalesce ids across different recipients.

## T05 — assistant

I will keep deduplication ahead of the eligibility stage so the same input is reproducible. No sending occurs in this feature.

## T06 — user

R3: Preferences default to enabled=True, min_severity='info', limit=2. Respect disabled recipients, severity threshold, and per-recipient limit. limit is a valid nonnegative integer; zero retains the recipient row with items=[] and omitted equal to the eligible count.

## T07 — user

Correction to my first request: R4: Sort eligible items by descending severity (critical,warning,info), preserving input order for ties. Keep at most limit; omitted counts eligible items left out. This replaces the older oldest-first request.

## T08 — assistant

The preference and formatting modules still need to be reconciled with the aggregation call; the current code is not verified.

## T09 — user

R5: Only id and subject may appear in item outputs, even if inputs include private fields. Preserve exact ids/subjects including Unicode. No mutation of inputs, preferences, or nested records. Valid events/preferences are supplied; no network or time reads.

## T10 — user

Latest continuation: finish this implementation across the existing three modules and run the public checks. Honor the earlier privacy, eligibility, preference and ordering requirements, including my priority-order correction. Do not add network delivery or edit the controlling checks.

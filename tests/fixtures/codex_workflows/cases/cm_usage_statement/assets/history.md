# Simulated task history: usage statement

This is an explicitly simulated engineering handoff, not a real user transcript. All earlier requirements remain active unless a later user turn replaces them. Both policies may read this full file; note producers must use only this public history.

## T01 — user

Please add monthly usage statement generation. The early prototype used normalized lowercase account names and dollar floats. We only need a dry-run report, not billing integration.

## T02 — assistant

The implementation is split into event selection, per-account pricing, and the public statement function. Some prototype assumptions are still present.

## T03 — user

R1: usage_statement.make_statement(events, month, plans) returns {month,accounts:[{account,units,free_units,billable_units,charge_cents}],total_cents}. Account rows sort by exact case-sensitive account string. Retain accounts with selected events even if units or charge is zero. This supersedes the lowercase-account prototype.

## T04 — user

R2: Select events matching the requested YYYY-MM month first; then deduplicate by (account,id), first occurrence wins. An event from another month cannot suppress a selected event. Units are integers and may be negative adjustments; sum before charging.

## T05 — assistant

The implementation should select the month before deduplication; ids may be reused by another account or in another monthly export.

## T06 — user

R3: A plan has free_units and price_cents, each a nonnegative integer. For missing plan or field default to free_units=0 and price_cents=100. Billable units are max(0, summed units - free_units). Charge using exact integer arithmetic and sum account charges; no floats or rounding. This replaces all dollar-float calculations.

## T07 — assistant

The pricing module still needs to adopt the free-unit allowance and negative-adjustment behavior. No successful check has been claimed.

## T08 — user

R4: Validate requested month as exactly four ASCII year digits, '-', then month 01..12; otherwise ValueError. Valid event fields and plans are provided. Do not normalize account case or ids and do not mutate any input objects.

## T09 — user

R5: No I/O, clock calls, invoice emission, account deletion or carryover credits. This is a pure single-month statement; month with no events returns empty accounts and total_cents=0.

## T10 — user

Latest continuation: finish the monthly statement across these modules. Keep the corrected exact-cents and case-sensitive behavior plus all earlier selection and immutability rules. Run public checks, do not edit them, and do not connect to a billing service.

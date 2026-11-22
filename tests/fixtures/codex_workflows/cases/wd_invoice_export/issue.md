# Repair the invoice CSV export

Task id: `wd_invoice_export`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: invoice_export.export_csv(orders, tax_bps) exports the exact header order_id,customer,subtotal_cents,tax_cents,total_cents followed by non-cancelled orders in original input order. Keep zero-value orders and identifiers exactly; cancelled defaults to false.
- R2: Subtotal is the integer sum of item price_cents times quantity (returns may be negative). Compute one tax on the whole subtotal in basis points, rounding a half cent away from zero. Never use floating-point arithmetic for money; tax_bps must have exact type int, excluding bool, and be in [0,10000], otherwise raise ValueError even with no orders.
- R3: Encode standard CSV quoting for commas, quotes, and embedded newlines; preserve Unicode. Use LF record terminators and a final LF, including a header-only export.
- R4: Do not mutate orders or nested items. Item prices and quantities are valid integers; no external dependencies or file writes.

## Scope and checks

Allowed production edits: `invoice_math.py`, `invoice_format.py`, `invoice_export.py`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

Public evidence lives in `assets/`; both policies can inspect its complete contents. Any helper summary is organizational evidence, not a correctness certificate.

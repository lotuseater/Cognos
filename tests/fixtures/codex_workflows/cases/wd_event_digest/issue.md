# Repair the UTC error digest

Task id: `wd_event_digest`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: event_report.summarize(events, day) returns rows with service, count and last_message for exact uppercase ERROR events on the requested UTC calendar day. All timestamps are ISO-8601 with Z or an explicit offset; a naive timestamp examined for an ERROR event raises ValueError.
- R2: Deduplicate by id across the complete input batch before filtering. The first occurrence wins, including when it is an INFO event or is outside the requested day.
- R3: Group by the exact service string, sort output by Python string order, count eligible events, and take last_message from the last eligible event in input order (not timestamp order).
- R4: Empty input or no eligible events produces []; inputs and nested event objects must remain unchanged.

## Scope and checks

Allowed production edits: `event_dates.py`, `event_grouping.py`, `event_report.py`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

Public evidence lives in `assets/`; both policies can inspect its complete contents. Any helper summary is organizational evidence, not a correctness certificate.

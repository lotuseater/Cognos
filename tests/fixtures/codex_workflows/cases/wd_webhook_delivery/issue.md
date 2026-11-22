# Repair the webhook delivery queue

Task id: `wd_webhook_delivery`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

- R1: delivery_queue.deliver(events, sender, max_attempts=3) returns one result per distinct nonempty string event id, first occurrence wins, in first-seen order. Validate all ids and exact-positive-int max_attempts before invoking sender; bool is invalid. Raise ValueError on invalid inputs.
- R2: Invoke sender(event_copy, attempt) with attempt numbered from 1 independently for each event. Every 2xx succeeds; retry only HTTP 429, 5xx, or TimeoutError, up to max_attempts. Every other HTTP code is a permanent failure. Propagate other exception types.
- R3: Return id/status/attempts/http_status for each event. Status is delivered, failed or exhausted; http_status is the last code or null after a TimeoutError. A failed or exhausted event must not prevent later events from being attempted.
- R4: Preserve original events and nested payloads even if sender mutates its argument; each attempt receives a fresh deep copy. Empty input yields []. No sleeps, network requests or dependencies; sender is injected.

## Scope and checks

Allowed production edits: `delivery_policy.py`, `delivery_transport.py`, `delivery_queue.py`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

Public evidence lives in `assets/`; both policies can inspect its complete contents. Any helper summary is organizational evidence, not a correctness certificate.

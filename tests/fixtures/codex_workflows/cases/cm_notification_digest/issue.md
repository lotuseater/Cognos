# Continue the notification digest

Task id: `cm_notification_digest`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.

## Requested work

Resume the latest user request in `assets/history.md`. That explicitly simulated conversation contains the complete earlier requirements and corrections; honor all active requirements. Both policies may read the full history, even when a handoff note is available. The source is an unfinished prototype, not an accepted implementation.

## Scope and checks

Allowed production edits: `digest_preferences.py`, `digest_present.py`, `notification_digest.py`. Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.

Run `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.

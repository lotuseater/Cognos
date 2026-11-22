# Complete an atomic record migration from competing partial patches

Repair the migration pipeline across record canonicalization and batch transaction handling. The workflow assets contain two incomplete candidate edits with real public-check receipts; selecting a file alone is insufficient to implement the full contract.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Input records is a list. Migrate each record from version1 (default) to version2: rename name to display_name, trim surrounding display-name whitespace, set version2, default enabled=true and tags=[]. Output records, error and failed_index; successful batch has error/failed_index null.

**R2.** For version1 only, enabled strings true/false are converted case-insensitively to booleans. Tags must be a list of strings; strip/lower them, drop whitespace-only tags, and deduplicate in first-seen order.

**R3.** The batch is atomic: any invalid record returns all original input records unchanged, its zero-based failed_index and its error code. No migrated prefix is returned or committed.

**R4.** If both name and display_name occur and their original values differ, return conflicting_name. Equal values are accepted, then name is removed.

**R5.** Version2 inputs are accepted idempotently under the same canonical name/tag/default rules, but their enabled value must already be an exact boolean. A second migration of a canonical result yields the same records.

**R6.** Duplicate ids within the batch return duplicate_id at the second occurrence and roll back the whole batch, even if those records are otherwise identical.

**R7.** Preserve unknown fields and nested JSON values without mutation. Only name/display_name, version, enabled and tags are transformed; preserve input record order.

**R8.** Each record must be a dictionary (invalid_record), id a nonempty string (invalid_id), version an exact integer1or2 (unsupported_version), name a nonempty trimmed string (invalid_name), and enabled an exact boolean after version1 conversion (invalid_enabled). Validate in that order, with conflicting_name checked before name validity.

**R9.** Invalid tags, including non-list or any non-string element, return invalid_tags. Empty/whitespace string tag elements are dropped, not errors. Validation failure cannot consume an id for a later operation because the whole batch fails.

**R10.** An empty batch succeeds with empty records. Stop on the first invalid record and report that index/code, never a later error.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

# Completed workflow evidence and measurement status

This folder preserves the completed 24-scenario/eight-mechanism Codex study: 48 final outcomes, 480/480 frozen requirement groups, three shared drafts, and six actual note producers. It also records a supplementary blind review of 24 selected candidates across the workflow and navigation studies.

**Native Codex usage remains unavailable. A proper repetition with native counters is still pending.** The saved tool-text counts are explicitly proxies and cannot be used as total input/output usage or billing data. See [the measurement investigation](../../research/codex_native_usage_investigation_2026_11.md).

## Files

- `measured_results.json`: byte-preserved collector result, including per-task evidence and actual observed clocks.
- `policy_comparison.json`: derived policy differences with explicit physical-stage units and shared-cost accounting.
- `independent_audit.json`: 14,312 artifact/arithmetic assertions across this study and the navigation repeat; zero discrepancies.
- `quality_review_summary.json`: unblinded join of the two completed blind reviews, including one concrete defect pattern in three navigation variants.
- `quality_review_verification.json`: independent focused reproduction and preservation evidence.
- `quality_review_output_hashes.json`: quality-output identities.
- `evidence.tar.gz`: raw requests, returns, judgments, frozen candidate patches/source, private assessment receipts, draft/note attachments, public diagnostics, blind review outputs, and focused reproduction provenance. Full upstream clones and model weights are excluded.
- `archive_manifest.json`: archive identity and size. The internal `EVIDENCE_MANIFEST.json` records each included file's bytes and SHA-256.

## Archive identity

- Files: 4,468 plus the internal manifest.
- Compressed bytes: 1,784,942.
- SHA-256: `eb8a20e45c8fd1280690f66fee2316cebd2b0afc14e1e8fe8d457cea36e28907`.
- All archive entries were read back and matched their recorded hashes.

Archive entries preserve workspace-relative provenance paths. Extract into a separate directory to inspect them. Historical absolute paths inside receipts identify the original experiment location; they are not a requirement to overwrite a current checkout. No model weights or provider credentials are required merely to inspect this evidence.

## Reports

- [Broader workflow results](../../research/codex_workflow_experiment_2026_11.md)
- [Supplementary quality review](../../research/codex_quality_review_2026_11.md)
- [Navigation repetition](../../research/codex_metrics_experiment_2026_11.md)
- [Qwen actual-counter repetitions](../../research/expanded_feedback_experiment_2026_11.md)
- [Native usage capture guide](../../research/codex_native_usage_import.md)

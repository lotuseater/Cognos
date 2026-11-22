"""Offline gates/accounting only: never execute a study or private checker."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
collector = importlib.import_module("collect_codex_multistep_trials")


class CollectorGuards(unittest.TestCase):
    def test_all_final_gate_including_declared_replacement_precedes_audit_and_grading(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            control = workspace / "cognos-codex-multistep-control"
            control.mkdir()
            manifest = {"planned_final_outcomes": 24, "planned_physical_stages": 36,
                        "replicates": 2, "stages": {}, "attachments": []}
            schedule = collector.expected_schedule()
            for sid, expected in schedule.items():
                project = workspace / sid
                (project / "_benchmark/work").mkdir(parents=True)
                receipt = {"frozen": True, "task_id": sid, "condition": expected["condition"]}
                (project / "_benchmark/work/receipt.json").write_text(json.dumps(receipt))
                config = control / (sid + ".json")
                config.write_text("{}")
                manifest["stages"][sid] = {**expected, "project": str(project), "config": str(config), "log_dir": str(workspace / "logs" / sid)}
            original = "navigation__graph_snapshot_query__r1__ordinary"
            replacement = "navigation__graph_snapshot_query__r101__ordinary"
            repeat_stage = dict(manifest["stages"][original], replicate=101)
            repeat_project = workspace / replacement
            (repeat_project / "_benchmark/work").mkdir(parents=True)
            repeat_receipt = repeat_project / "_benchmark/work/receipt.json"
            repeat_receipt.write_text(json.dumps({"frozen": False, "task_id": replacement, "condition": "ordinary"}))
            repeat_stage["project"] = str(repeat_project)
            repeat_stage["log_dir"] = str(workspace / "logs" / replacement)
            manifest["stages"][replacement] = repeat_stage
            manifest["capture_replacements"] = {original: {"replacement_stage_id": replacement,
                "instrumentation_only": True, "private_results_unseen": True, "reason": "Offline capture-repair gate smoke"}}
            (control / "manifest.json").write_text(json.dumps(manifest))
            output = workspace / "assessment"
            with mock.patch.object(collector, "audit_stage") as audit, mock.patch.object(collector, "run_private_grade") as grade, mock.patch.object(collector.preparation, "verify_freeze") as freeze:
                with self.assertRaises(collector.CollectionGateError):
                    collector.collect(workspace, output)
                audit.assert_not_called()
                grade.assert_not_called()
                freeze.assert_not_called()
                self.assertFalse(output.exists())
            repeat_receipt.write_text(json.dumps({"frozen": True, "task_id": replacement, "condition": "ordinary"}))
            contexts = collector.require_all_frozen(manifest)
            self.assertEqual(len(contexts), 37)
            self.assertEqual(sum(row["primary_final_outcome"] for row in contexts.values()), 24)
            self.assertFalse(contexts[original]["primary_final_outcome"])
            self.assertTrue(contexts[replacement]["primary_final_outcome"])
            self.assertEqual(contexts[replacement]["logical_replicate"], 1)
            self.assertEqual(contexts[replacement]["stage"]["replicate"], 101)

    def test_policy_charging_counts_shared_draft_per_policy_and_once_physically(self):
        def stage(sid, family, tokens, seconds, parents=()):
            metric = {key: 0 for key in collector.measurement.SUM_FIELDS}
            metric.update(authored_output_tokens_o200k=tokens, elapsed_seconds=seconds,
                authored_output_tokens_by_kind={"edit": tokens}, returned_text_tokens_by_kind={}, rejection_reasons={},
                time_to_first_successful_public_check_seconds=None, final_public_check_matches_source=False,
                frozen=True, budget_compliant=True, recorder_audit_checks=1, recorder_audit_violations=[])
            return {"stage_id": sid, "family": family, "parent_stage_ids": list(parents), "metrics": metric,
                    "integrity_pass": True, "budget_compliant": True, "treatment_compliant": True}
        rows = {row["stage_id"]: row for row in (
            stage("draft", "draft", 100, 4), stage("note_generic", "note", 10, 5),
            stage("note_structured", "note", 20, 6),
            stage("generic", "final", 1000, 10, ("draft", "note_generic")),
            stage("structured", "final", 2000, 20, ("draft", "note_structured")))}
        generic = collector.charge_pipeline(rows["generic"], rows)
        structured = collector.charge_pipeline(rows["structured"], rows)
        physical = collector.aggregate_stage_rows(rows.values())
        self.assertEqual(generic["authored_output_tokens_o200k"], 1110)
        self.assertEqual(structured["authored_output_tokens_o200k"], 2120)
        self.assertEqual(physical["authored_output_tokens_o200k"], 3130)
        self.assertEqual(generic["charged_stage_count"], 3)
        self.assertEqual(physical["charged_stage_count"], 5)
        self.assertEqual(generic["elapsed_seconds"], 19)
        self.assertEqual(structured["elapsed_seconds"], 30)
        # Unknown cost is never silently treated as a free stage.
        rows["draft"]["metrics"]["authored_output_tokens_o200k"] = None
        unknown = collector.charge_pipeline(rows["generic"], rows)
        self.assertIsNone(unknown["authored_output_tokens_o200k"])
        self.assertEqual(unknown["known_metric_subtotals"]["authored_output_tokens_o200k"], 1010)
        self.assertEqual(unknown["missing_metric_stage_ids"]["authored_output_tokens_o200k"], ["draft"])
        # Achieved draft preservation remains different from fixing failed S1 groups.
        draft = {"stage_id": "draft", "integrity_pass": True, "assessment": {"groups": [
            {"key": "g01", "passed": True}, {"key": "g02", "passed": False}]}}
        final = {"assessment": {"groups": [{"key": "g01", "passed": False},
                 {"key": "g02", "passed": True}, {"key": "g13", "passed": True}]}}
        preserved = collector.preservation(final, draft)
        self.assertEqual(preserved["regressed_achieved_draft_groups"], ["g01"])
        self.assertEqual(preserved["stage1_groups_newly_fixed"], ["g02"])
        self.assertEqual(preserved["new_stage2_groups_passed"], 1)

    def test_ancillary_replacement_actual_parents_charging_and_explicit_empty_note(self):
        planned = collector.expected_schedule()
        manifest = {"stages": {sid: dict(row) for sid, row in planned.items()}, "capture_replacements": {}}
        nav = "navigation__graph_snapshot_query__r1__ordinary"
        nav101 = "navigation__graph_snapshot_query__r101__ordinary"
        nav201 = "navigation__graph_snapshot_query__r201__ordinary"
        original_note = "note__field_sync__r1__note_generic"
        fresh_note = "note__field_sync__r101__note_generic"
        draft = "draft__field_sync__r1__draft"
        final = "final__field_sync__r1__generic"
        for original, replacement, replicate in ((nav, nav101, 101), (nav101, nav201, 201), (original_note, fresh_note, 101)):
            manifest["stages"][replacement] = dict(manifest["stages"][original], replicate=replicate)
            manifest["capture_replacements"][original] = {"replacement_stage_id": replacement,
                "instrumentation_only": True, "private_results_unseen": True, "reason": "Offline repair case"}
        # Canonical JSON order may place the intermediate r101 declaration first.
        manifest["capture_replacements"] = dict(sorted(manifest["capture_replacements"].items()))
        manifest["stages"][final]["parents"] = [draft, fresh_note]
        schedule, primary, slots = collector.capture_plan(manifest)
        self.assertEqual(len(schedule), 39)
        self.assertEqual(len(primary), 36)
        self.assertEqual(primary[nav], nav201)
        self.assertEqual(primary[original_note], fresh_note)
        self.assertEqual(slots[nav201], nav)
        self.assertEqual(slots[fresh_note], original_note)
        self.assertEqual(schedule[final]["parents"], [draft, fresh_note])
        self.assertEqual(set(schedule)-set(primary.values()), {nav, nav101, original_note})

        def row(sid, family, tokens, parents=()):
            metric = {key: 0 for key in collector.measurement.SUM_FIELDS}
            metric.update(authored_output_tokens_o200k=tokens, elapsed_seconds=1,
                authored_output_tokens_by_kind={"edit": tokens}, returned_text_tokens_by_kind={}, rejection_reasons={},
                time_to_first_successful_public_check_seconds=None, final_public_check_matches_source=False,
                frozen=True, budget_compliant=True, recorder_audit_checks=1, recorder_audit_violations=[])
            return {"stage_id": sid, "family": family, "parent_stage_ids": list(parents), "metrics": metric,
                    "integrity_pass": True, "budget_compliant": True, "treatment_compliant": family != "note"}
        rows = {r["stage_id"]: r for r in (row(draft, "draft", 100), row(original_note, "note", 20),
                row(fresh_note, "note", 30), row(final, "final", 1000, (draft, fresh_note)))}
        charged = collector.charge_pipeline(rows[final], rows)
        self.assertEqual(charged["charged_stage_ids"], [draft, fresh_note, final])
        self.assertEqual(charged["authored_output_tokens_o200k"], 1130)
        self.assertEqual(collector.aggregate_stage_rows(rows.values())["authored_output_tokens_o200k"], 1150)
        self.assertFalse(charged["pipeline_treatment_compliant"])
        with self.assertRaises(collector.CollectionGateError):
            collector.run_private_grade(rows[fresh_note], None, None, None)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            note_root, final_root = root / "note", root / "final"
            for project in (note_root, final_root):
                (project / "_benchmark/work").mkdir(parents=True)
            previous = {"upstream_stage": draft, "source_hashes": {}, "receipt_sha256": "draft-sha",
                        "final_report": "Actual draft report", "public_checks": []}
            evidence_hashes = {}
            for name, data in (("PREVIOUS_STAGE.json", json.dumps(previous).encode()),
                               ("stage1_trace.json", b"[]"), ("previous_stage.patch", b"")):
                rel = "_benchmark/" + name
                for project in (note_root, final_root):
                    (project / rel).write_bytes(data)
                evidence_hashes[rel] = collector.recorder.sha(data)
            (final_root / "_benchmark/handoff.txt").write_bytes(b"")
            addendum = root / "fallback.md"
            addendum.write_text("Declared before private grading: deliver exact empty bytes when the measured note write failed.")
            empty_hash = collector.recorder.sha(b"")
            contexts = {
                draft: {"stage": {"family": "draft", "project": str(root / "draft"), "log_dir": str(root / "draft-log"),
                                  "initial_file_hashes": {}, "initial_git_commit": "unused"},
                        "receipt": {"final_source_hashes": {}, "task_binding": {"source_paths": []}, "operation_log": [],
                                    "final_report": "Actual draft report", "utc_end": "2026-01-01T00:00:01+00:00"}},
                fresh_note: {"stage": {"family": "note", "project": str(note_root), "parents": [draft],
                                       "initial_file_hashes": evidence_hashes},
                             "receipt": {"task_binding": {"initial_source_hashes": {}, "initial_protected_hashes": {}},
                                         "final_work_artifact_hashes": {}, "operation_log": [],
                                         "utc_start": "2026-01-01T00:00:02+00:00", "utc_end": "2026-01-01T00:00:03+00:00"}},
                final: {"stage": {"family": "final", "project": str(final_root), "parents": [draft, fresh_note],
                                  "initial_file_hashes": {**evidence_hashes, "_benchmark/handoff.txt": empty_hash}},
                        "receipt": {"task_binding": {"initial_source_hashes": {}}, "utc_start": "2026-01-01T00:00:04+00:00"}},
            }
            attachment_manifest = {"attachments": [
                {"kind": "draft_to_note", "upstream": draft, "downstream": fresh_note,
                 "upstream_receipt_sha256": "draft-sha", "source_hashes": {}, "attached_at_utc": "2026-01-01T00:00:01.5+00:00"},
                {"kind": "draft_note_to_final", "upstream": draft, "note_stage": fresh_note, "downstream": final,
                 "upstream_receipt_sha256": "draft-sha", "note_receipt_sha256": "note-sha", "source_hashes": {},
                 "attached_at_utc": "2026-01-01T00:00:03.5+00:00", "note_available": False,
                 "note_sha256": empty_hash, "note_characters": 0, "note_within_limit": True,
                 "fallback_addendum_path": str(addendum), "fallback_addendum_sha256": collector.sha(addendum)}]}
            audit_rows = {sid: {"receipt_sha256": digest, "attachment_violations": []}
                          for sid, digest in ((draft, "draft-sha"), (fresh_note, "note-sha"), (final, "final-sha"))}
            with mock.patch.object(collector.subprocess, "check_output", return_value=b""):
                audited = collector.audit_attachments(attachment_manifest, contexts, audit_rows)
            self.assertTrue(all(not item["violations"] for item in audited), audited)
            note_status = collector.note_compliance(contexts[fresh_note])
            self.assertFalse(note_status["note_exists"])
            self.assertFalse(note_status["note_protocol_compliant"])


if __name__ == "__main__":
    unittest.main()

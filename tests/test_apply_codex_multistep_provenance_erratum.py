"""Offline synthetic evidence only; no candidate, adapter, or checker execution."""
from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
helper = importlib.import_module("apply_codex_multistep_provenance_erratum")


class ErratumGuards(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.summary_path = self.root / "assessment/summary.json"
        self.erratum_path = self.root / "audit.json"
        self.output = self.root / "assessment/audited_summary.json"
        self.make_evidence()

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(value, sort_keys=True) + "\n").encode() if not isinstance(value, bytes) else value
        path.write_bytes(data)
        return helper.sha(data)

    def make_evidence(self):
        adapter, collector = self.root / "adapter.py", self.root / "collector.py"
        adapter_sha = self.write(adapter, b"# Synthetic artifact; never executed.\n")
        collector_sha = self.write(collector, b"# Synthetic frozen collector identity.\n")
        rows, audits = [], []
        for sid, count in helper.EXPECTED_CALLS.items():
            project, log = self.root / "trials" / sid, self.root / "logs" / sid
            config_path = self.root / "configs" / (sid + ".json")
            directory = self.summary_path.parent / "stages" / sid
            state = project / "_benchmark/work/state"
            sequence = 4 if sid == "navigation__graph_snapshot_query__r2__serena" else 5
            folder = log / ("operation_%03d" % sequence)
            requests_path, response_path = project / "_benchmark/work/requests.json", project / "_benchmark/work/response.json"
            configured = {"python": str(self.root / "python"), "adapter": str(adapter),
                          "isolated_state": str(state), "allowed_tools": ["find_symbol"]}
            config_sha = self.write(config_path, {"serena": configured})
            requested = [{"tool": "find_symbol", "arguments": {"relative_path": "src/code.py", "name_path_pattern": str(i)}}
                         for i in range(count)]
            calls = [{**item, "ok": True, "raw": "captured provider text", "elapsed_seconds": 0.1, "error": None}
                     for item in requested]
            report = {"project": str(project), "backend": "actual_serena_python_api_lsp", "inference_calls": 0,
                      "initialization_error": None, "serena_source_commit": "a" * 40, "serena_version": "test",
                      "languages": ["python"], "elapsed_seconds": 1.0, "calls": calls}
            requests_sha, response_sha = self.write(requests_path, requested), self.write(response_path, report)
            argv = [configured["python"], str(adapter), "--project", str(project), "--state-dir", str(state),
                    "--requests", str(requests_path), "--output", str(response_path)]
            request = {"command": ["python", "-c", "# Frozen synthetic wrapper; never execute"]}
            request_sha = self.write(folder / "request.json", request)
            stdout_sha = self.write(folder / "stdout.bytes", response_path.read_bytes())
            operation = {"sequence": sequence, "command": request["command"], "request_sha256": request_sha,
                         "artifacts": {"stdout.bytes": {"sha256": stdout_sha}}, "subprocess_executed": True,
                         "returncode": 0, "timed_out": False, "rejected": None}
            record_sha = self.write(folder / "record.json", operation)
            source_sha = self.write(project / "src/code.py", b"# Frozen synthetic candidate; never execute.\n")
            work_hashes = {"_benchmark/work/requests.json": requests_sha, "_benchmark/work/response.json": response_sha}
            receipt = {"frozen": True, "task_id": sid, "final_source_hashes": {"src/code.py": source_sha},
                       "final_work_artifact_hashes": work_hashes, "operation_log": [operation], "final_record_sha256": record_sha}
            receipt_sha = self.write(project / "_benchmark/work/receipt.json", receipt)
            self.write(log / "receipt.json", receipt)
            self.write(directory / "solver_receipt.json", receipt)
            self.write(directory / "config.json", {"serena": configured})
            hashes = {**work_hashes, "src/code.py": source_sha, "_benchmark/work/receipt.json": receipt_sha}
            for relative in hashes:
                self.write(directory / "candidate" / relative, (project / relative).read_bytes())
            snapshot = {"directory": str(directory), "candidate_path": str(directory / "candidate"),
                        "file_hashes": hashes, "source_hashes": receipt["final_source_hashes"], "receipt_sha256": receipt_sha}
            self.write(directory / "snapshot.json", snapshot)
            old_errors = ["Serena evidence operation 4: Expected one command option --project"] if sequence == 4 else []
            tool_use = {"graphify_evidence": [], "policy_violations": old_errors, "provenance_scope": "Captured evidence only",
                        "recorded_graphify_attempts": 0, "recorded_serena_adapter_attempts": int(bool(old_errors)),
                        "required_tool": "serena", "required_tool_met": False, "serena_evidence": [],
                        "successful_serena_calls": 0, "tool_policy_compliant": False,
                        "valid_bound_graphify_queries": 0, "verified_serena_calls": 0}
            violated = sid == "navigation__working_memory_batch__r2__serena"
            violations = ["Undeclared new project files: ['wizard_state.db']"] if violated else []
            metric = {"model_input_tokens": None, "model_output_tokens": None, "reasoning_tokens": None,
                      "authored_output_tokens_o200k": 10, "elapsed_seconds": 2.5}
            row = {"stage_id": sid, "family": "navigation", "condition": "serena", "primary_stage": True,
                   "primary_final_outcome": True, "parent_stage_ids": [], "project": str(project), "log_dir": str(log),
                   "config_path": str(config_path), "config_sha256": config_sha, "receipt_sha256": receipt_sha,
                   "snapshot": snapshot, "tool_use": tool_use, "metrics": metric, "local_treatment_compliant": False,
                   "treatment_compliant": False, "upstream_treatment_compliant": True, "integrity_violations": violations,
                   "project_membership_violations": violations, "project_membership_pass": not violated,
                   "integrity_pass": not violated, "valid_functional_pass": not violated, "functional_pass": True,
                   "budget_compliant": True, "assessment": {"groups_passed": 3, "groups_total": 3},
                   "charged_pipeline_metrics": {**metric, "charged_stage_ids": [sid], "pipeline_treatment_compliant": False,
                                                "pipeline_integrity_pass": not violated, "pipeline_budget_compliant": True}}
            compact_calls = [{key: call[key] for key in ("tool", "arguments", "ok", "elapsed_seconds", "error")} for call in calls]
            entry = {"sequence": sequence, "command": request["command"], "request_sha256": request_sha,
                     "returncode": 0, "subprocess_executed": True, "calls": compact_calls, "verified": True, "errors": [],
                     "report_path": str(response_path), "report_sha256": response_sha, "requests_path": str(requests_path),
                     "requests_sha256": requests_sha, "serena_version": "test", "serena_source_commit": "a" * 40,
                     "backend": report["backend"], "languages": ["python"], "initialization_error": None,
                     "adapter_elapsed_seconds": 1.0, "verification_method": helper.VERIFICATION_METHOD, "resolved_adapter_argv": argv}
            corrected_tool = {**tool_use, "required_tool_met": True, "policy_violations": [], "tool_policy_compliant": True,
                              "recorded_serena_adapter_attempts": 1, "verified_serena_calls": count,
                              "successful_serena_calls": count, "serena_evidence": [entry]}
            audit = {"stage_id": sid, "verification_pass": True, "checks": {"independent_static_audit": True},
                     "original_tool_use": copy.deepcopy(tool_use), "original_classification": {"local_treatment_compliant": False, "treatment_compliant": False},
                     "corrected_classification": {key: True for key in ("required_tool_met", "local_treatment_compliant", "treatment_compliant", "pipeline_treatment_compliant")},
                     "corrected_tool_use": corrected_tool, "source_integrity_unchanged": not violated,
                     "retained_integrity_violations": violations, "config_path": str(config_path), "config_sha256": config_sha,
                     "configured_project": str(project), "configured_python": configured["python"], "configured_adapter": str(adapter),
                     "configured_adapter_sha256": adapter_sha, "configured_state": str(state), "allowed_tools": configured["allowed_tools"],
                     "receipt_path": str(log / "receipt.json"), "receipt_sha256": receipt_sha, "operation_sequence": sequence,
                     "request_path": str(folder / "request.json"), "request_sha256": request_sha,
                     "record_path": str(folder / "record.json"), "record_sha256": record_sha,
                     "stdout_path": str(folder / "stdout.bytes"), "stdout_sha256": stdout_sha,
                     "actual_adapter_argv": argv, "requests_path": str(requests_path), "requests_sha256": requests_sha,
                     "response_path": str(response_path), "response_sha256": response_sha, "report_backend": report["backend"],
                     "report_source_commit": "a" * 40, "report_languages": ["python"], "calls": compact_calls, "successful_calls": count}
            rows.append(row)
            audits.append(audit)
        freeze_path = self.summary_path.parent / "all_candidates_frozen_before_grading.json"
        freeze_sha = self.write(freeze_path, {"stages": [{key: row[key] for key in ("stage_id", "snapshot", "receipt_sha256", "metrics")} for row in rows]})
        for row in rows:
            directory = Path(row["snapshot"]["directory"])
            grading = {"all_candidates_frozen_receipt_sha256": freeze_sha, "assessment": row["assessment"],
                       "stdout_sha256": self.write(directory / "grading.stdout.bytes", b"saved grading output"),
                       "stderr_sha256": self.write(directory / "grading.stderr.bytes", b"")}
            row["private_grading"] = grading
            self.write(directory / "private_assessment.json", grading)
            self.write(directory / "result.json", row)
        self.original = {"schema_version": 1, "collector_sha256": collector_sha, "native_usage_available": False,
                         "model_input_tokens": None, "model_output_tokens": None, "reasoning_tokens": None,
                         "all_candidates_frozen_receipt": str(freeze_path), "all_candidates_frozen_receipt_sha256": freeze_sha,
                         "physical_stage_count": 4, "scheduled_final_outcomes": 4, "final_rows": rows, "draft_rows": [],
                         "note_rows": [], "supplementary_rows": [], "final_quality": {"treatment_compliant_outcomes": 0, "functional_passes": 4},
                         "summary": {"navigation": {"serena": {"required_tool_met_outcomes": 0, "quality": {"treatment_compliant_outcomes": 0}}}}}
        source_sha = self.write(self.summary_path, self.original)
        self.audit = {"schema_version": 1, "original_summary_path": str(self.summary_path), "original_summary_sha256": source_sha,
                      "collector_path": str(collector), "original_collector_sha256": collector_sha, "verified_stage_count": 4,
                      "verified_successful_serena_calls": 8, "reason": "Synthetic wrapper audit", "scope": "Reporting only", "stages": audits}
        self.write(self.erratum_path, self.audit)

    def test_full_export_is_separate_and_preserves_all_nonmetadata_fields(self):
        before = self.summary_path.read_bytes()
        result = helper.apply_erratum(self.summary_path, self.erratum_path)
        self.assertEqual(self.summary_path.read_bytes(), before)
        self.assertEqual(json.loads(self.output.read_text()), result)
        helper.assert_only_allowed_changes(self.original, result)
        self.assertEqual(result["final_quality"]["treatment_compliant_outcomes"], 4)
        self.assertEqual([r["tool_use"]["successful_serena_calls"] for r in result["final_rows"]], [2, 3, 2, 1])
        self.assertFalse(result["final_rows"][-1]["integrity_pass"])
        self.assertIn("wizard_state.db", result["final_rows"][-1]["integrity_violations"][0])
        with self.assertRaisesRegex(helper.ErratumError, "overwrite"):
            helper.apply_erratum(self.summary_path, self.erratum_path)

    def test_rejects_wrong_source_digest_before_export(self):
        self.audit["original_summary_sha256"] = "0" * 64
        self.write(self.erratum_path, self.audit)
        with self.assertRaisesRegex(helper.ErratumError, "SHA-256 mismatch"):
            helper.apply_erratum(self.summary_path, self.erratum_path)
        self.assertFalse(self.output.exists())

    def test_rejects_mismatched_provider_evidence(self):
        Path(self.audit["stages"][0]["response_path"]).write_bytes(b'{"forged":true}\n')
        with self.assertRaisesRegex(helper.ErratumError, "SHA-256 mismatch"):
            helper.apply_erratum(self.summary_path, self.erratum_path)
        self.assertFalse(self.output.exists())

    def test_rejects_audited_call_claim_that_disagrees_with_frozen_report(self):
        self.audit["stages"][0]["corrected_tool_use"]["successful_serena_calls"] = 99
        self.write(self.erratum_path, self.audit)
        with self.assertRaisesRegex(helper.ErratumError, "corrected tool metadata mismatch"):
            helper.apply_erratum(self.summary_path, self.erratum_path)
        self.assertFalse(self.output.exists())

    def test_rejects_changes_outside_allowed_metadata(self):
        mutations = (("metrics", "authored_output_tokens_o200k", 999),
                     ("metrics", "model_output_tokens", 0),
                     ("assessment", "groups_passed", 0),
                     ("private_grading", "stdout_sha256", "0" * 64),
                     ("charged_pipeline_metrics", "charged_stage_ids", []))
        for section, key, value in mutations:
            with self.subTest(section=section, key=key):
                changed = copy.deepcopy(self.original)
                changed["final_rows"][0][section][key] = value
                with self.assertRaisesRegex(helper.ErratumError, "outside allowed"):
                    helper.assert_only_allowed_changes(self.original, changed)

    def test_rejects_changed_frozen_snapshot(self):
        candidate = Path(self.original["final_rows"][0]["snapshot"]["candidate_path"])
        (candidate / "src/code.py").write_bytes(b"changed source")
        with self.assertRaisesRegex(helper.ErratumError, "SHA-256 mismatch"):
            helper.apply_erratum(self.summary_path, self.erratum_path)
        self.assertFalse(self.output.exists())

    def test_rejects_original_or_solver_output_destination(self):
        for destination in (self.summary_path, Path(self.original["final_rows"][0]["project"]) / "new.json"):
            with self.subTest(destination=destination):
                with self.assertRaises(helper.ErratumError):
                    helper.apply_erratum(self.summary_path, self.erratum_path, destination)


if __name__ == "__main__":
    unittest.main()

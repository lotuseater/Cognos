"""Focused offline recorder smoke; no model call or benchmark/private grader.

Run with cognos-deps/metrics-venv/bin/python -m unittest discover -s tests
    -p test_codex_multistep_metrics.py -v
All projects and evidence are temporary, and the two prior tools stay untouched.
"""
from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import tiktoken


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
recorder = importlib.import_module("codex_multistep_tool")
metrics = importlib.import_module("summarize_codex_multistep_metrics")


class RecorderSmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project, self.logs = self.root / "project", self.root / "logs"
        (self.project / "src").mkdir(parents=True)
        (self.project / "_benchmark/work").mkdir(parents=True)
        (self.project / "src/work.py").write_text("VALUE = 1\n")
        (self.project / "issue.md").write_text("Temporary instrumentation smoke only.\n")
        (self.project / "_benchmark/public_check.py").write_text(
            "import json\nfrom pathlib import Path\n"
            "ok = Path('src/work.py').read_text() == 'VALUE = 2\\n'\n"
            "print(json.dumps({'fully_passing': ok, 'groups_passed': int(ok), 'groups_total': 1}))\n"
            "raise SystemExit(0 if ok else 1)\n")
        self.checker = [sys.executable, "_benchmark/public_check.py"]
        self.metadata = {"task_id": "offline_smoke", "editable_files": ["src/work.py"],
                         "allowed_new_helper_dirs": ["src"],
                         "protected_public_paths": ["issue.md", "_benchmark/public_check.py"],
                         "public_check_command": self.checker}
        self.limits = dict(max_operations=40, max_seconds=600, max_public_checks=4, return_chars=1000)
        self.requests = []
        self.write_metadata()

    def write_metadata(self):
        (self.project / "_benchmark/TASK_METADATA.json").write_text(json.dumps(self.metadata))

    def call(self, payload, *, raw=None, limits=None):
        options = limits or self.limits
        command = [sys.executable, str(TOOLS / "codex_multistep_tool.py"),
                   "--project", str(self.project), "--log-dir", str(self.logs)]
        for key, value in options.items():
            command += ["--" + key.replace("_", "-"), str(value)]
        request_bytes = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode()
        completed = subprocess.run(command, input=request_bytes, capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode())
        self.requests.append(payload)
        state = json.loads((self.logs / "state.json").read_text())
        directory = self.logs / ("operation_%03d" % state["records"])
        row = json.loads((directory / "record.json").read_text())
        self.assertEqual(completed.stdout, (directory / "returned_text.txt").read_bytes())
        self.assertEqual((directory / "request.json").read_bytes(), request_bytes)
        return row, directory, completed.stdout.decode()

    def start(self):
        return self.call({"kind": "start", "task_id": "offline_smoke", "condition": "offline", "text": "Beginning full instrumentation smoke."})

    def finish(self):
        return self.call({"kind": "finish", "final_report": "Full final report: observed behavior, changes, tests, limitations and remaining uncertainty. Public checks do not establish private correctness."})

    def measure(self):
        return metrics.measure_task(self.project, self.logs, **self.limits)

    def assert_clean(self, result):
        self.assertEqual(result["recorder_audit_violations"], [])
        self.assertGreater(result["recorder_audit_checks"], 50)
        for key in recorder.NATIVE_FIELDS:
            self.assertIsNone(result[key])

    def test_full_payload_accounting_failure_truncation_and_four_public_checks(self):
        self.start()
        fail, faildir, display = self.call({"kind": "diagnostic", "purpose": "Exercise failure and byte retention",
            "command": [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'RECEIVED_'*500+b'\\xff'); sys.stderr.write('expected failure'); raise SystemExit(7)"]})
        self.assertEqual(fail["returncode"], 7)
        self.assertTrue(fail["returned_output_truncated"])
        self.assertEqual(len(display), 1000)
        self.assertIn(b"\xff", (faildir / "stdout.bytes").read_bytes())
        edit = {"kind": "edit", "purpose": "Write source and a generated ledger once",
                "command": [sys.executable, "-c", "from pathlib import Path; Path('src/work.py').write_text('VALUE = 2\\n'); Path('_benchmark/work/ledger.md').write_text('LEDGER_CREATED_FROM_RECORDED_CODE\\n')"]}
        self.call(edit)
        response = {"content": [{"type": "text", "text": "EXTERNAL_RESPONSE_ONLY"}],
                    "structuredContent": {"duplicate": "EXTERNAL_RESPONSE_ONLY"}, "isError": False}
        external_request = {"kind": "navigation", "tool_name": "offline.lookup", "arguments": {"query": "value"},
                            "external_elapsed_seconds": 0.01, "external_response": response}
        raw = (json.dumps(external_request, indent=2).replace("\n", "\r\n") + "\r\n").encode()
        external, extdir, external_display = self.call(external_request, raw=raw)
        self.assertEqual(external_display.count("EXTERNAL_RESPONSE_ONLY"), 1)
        self.assertNotIn(b"EXTERNAL_RESPONSE_ONLY", (extdir / "authored_request.txt").read_bytes())
        self.assertIn(b"EXTERNAL_RESPONSE_ONLY", (extdir / "request.json").read_bytes())
        note, notedir, _ = self.call({"kind": "note", "text": "NARRATIVE_LEDGER_NOTE: the source edit was observed and its limitation is explicit."})
        self.assertEqual((notedir / "note.txt").read_text(), self.requests[-1]["text"])
        for _ in range(4):
            row, _, _ = self.call({"kind": "test", "controlling_public_check": True, "command": self.checker})
            self.assertTrue(row["successful_public_check"])
        over, _, _ = self.call({"kind": "test", "controlling_public_check": True, "command": self.checker})
        self.assertEqual(over["rejected"], "public_check_invocation_limit")
        self.assertFalse(over["subprocess_executed"])
        self.finish()
        summary = self.measure()
        self.assert_clean(summary)
        encoding = tiktoken.get_encoding("o200k_base")
        independent_total = 0
        for request in self.requests:
            authored = {k: v for k, v in request.items() if k != "external_response"}
            text = json.dumps(authored, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            independent_total += len(encoding.encode(text, disallowed_special=()))
        self.assertEqual(summary["authored_output_tokens_o200k"], independent_total)
        self.assertEqual(sum(summary["authored_output_tokens_by_kind"].values()), independent_total)
        self.assertGreater(summary["authored_output_tokens_by_kind"]["start"], 0)
        self.assertGreater(summary["authored_output_tokens_by_kind"]["note"], 0)
        self.assertGreater(summary["authored_output_tokens_by_kind"]["finish"], 0)
        self.assertEqual(summary["public_check_attempts"], 5)
        self.assertEqual(summary["public_check_budget_consumed"], 4)
        self.assertEqual(summary["public_check_invocations"], 4)
        self.assertEqual(summary["successful_public_checks"], 4)
        self.assertIsNotNone(summary["time_to_first_successful_public_check_seconds"])
        self.assertTrue(summary["final_public_check_matches_source"])
        self.assertEqual(summary["subprocess_failures"], 1)
        self.assertEqual(summary["truncated_responses"], 1)
        aggregated = metrics.aggregate([summary, summary])
        self.assertEqual(aggregated["authored_output_tokens_o200k"], independent_total * 2)
        self.assertEqual(aggregated["charged_stage_count"], 2)
        self.assertEqual(metrics.aggregate([])["charged_stage_count"], 0)
        # One corruption is enough to prove the saved display is audited rather
        # than trusted merely because the summary/journal state agrees.
        path = faildir / "returned_text.txt"
        path.write_bytes(path.read_bytes() + b"altered")
        corrupted = self.measure()
        self.assertTrue(any("Artifact digest mismatch" in x for x in corrupted["recorder_audit_violations"]))
        self.assertTrue(any("Exact returned display mismatch" in x for x in corrupted["recorder_audit_violations"]))

    def test_budget_freezes_and_finish_survives_exhaustion(self):
        self.limits["max_operations"] = 2
        self.start()
        changed = dict(self.limits, max_operations=99)
        invalid, _, _ = self.call({"kind": "note", "text": "Budget edit must fail."}, limits=changed)
        self.assertIn("frozen", invalid["validation_error"])
        self.call({"kind": "note", "text": "The second budgeted note."})
        rejected, _, _ = self.call({"kind": "note", "text": "This rejected narrative still counts as authored output."})
        self.assertEqual(rejected["rejected"], "substantive_operation_limit")
        self.finish()
        summary = self.measure()
        self.assert_clean(summary)
        self.assertEqual(summary["substantive_operations"], 2)
        self.assertEqual(summary["attempted_substantive_operations"], 3)
        self.assertEqual(summary["validation_errors"], 1)
        self.assertEqual(summary["rejected_operations"], 1)
        self.assertTrue(summary["frozen"])

    def test_timeout_and_expired_task_clock(self):
        self.start()
        row, _, _ = self.call({"kind": "diagnostic", "timeout": 0.03,
                              "command": [sys.executable, "-c", "import time; print('before timeout', flush=True); time.sleep(2)"]})
        self.assertTrue(row["timed_out"])
        self.finish()
        self.assert_clean(self.measure())
        # A separate short budget checks wall-time rejection, not process timeout.
        self.logs = self.root / "time-limit-logs"
        self.requests = []
        self.limits["max_seconds"] = 0.04
        self.start()
        time.sleep(0.05)
        row, _, _ = self.call({"kind": "note", "text": "Late text remains recorded."})
        self.assertEqual(row["rejected"], "task_elapsed_time_limit")
        self.finish()
        summary = self.measure()
        self.assert_clean(summary)
        self.assertFalse(summary["budget_compliant"])
        self.assertGreater(summary["elapsed_budget_overrun_seconds"], 0)

    def test_public_command_and_protected_input_binding(self):
        self.start()
        wrong, _, _ = self.call({"kind": "test", "controlling_public_check": True,
                                "command": [sys.executable, "-c", "print('{\"fully_passing\":true}')"]})
        self.assertFalse(wrong["subprocess_executed"])
        self.assertIn("exactly match", wrong["validation_error"])
        self.call({"kind": "edit", "command": [sys.executable, "-c", "from pathlib import Path; Path('issue.md').write_text('changed protected input')"]})
        changed, _, _ = self.call({"kind": "test", "controlling_public_check": True, "command": self.checker})
        self.assertFalse(changed["public_check_executed"])
        self.assertIn("Protected", changed["validation_error"])
        self.finish()
        summary = self.measure()
        self.assertFalse(summary["final_public_check_matches_source"])
        self.assertEqual(summary["public_check_invocations"], 0)
        self.assertIsNone(summary["time_to_first_successful_public_check_seconds"])
        self.assertIn("Protected task inputs changed", summary["recorder_audit_violations"])

    def test_graphify_allowlist_and_closed_failure_display(self):
        self.metadata["graphify_scope"] = {"repository_id": "offline-repo", "commit_sha": "offline-commit", "allowed_paths": ["src/work.py"]}
        self.write_metadata()
        self.start()
        context = ("## heading\nPreamble is not displayed.\n"
                   "NODE allowed() [src=src/work.py loc=L1]\n  summary: def allowed():\n```\ndef allowed():\n    return 'ALLOWED_BODY'\n```\n\n"
                   "NODE excluded() [src=outside/private.py loc=L1]\n  summary: def excluded():\n```\ndef excluded():\n    return 'EXCLUDED_SECRET'\n```\n\n"
                   "## RELATIONSHIPS\nEXCLUDED_RELATIONSHIP\n")
        response = {"content": [{"type": "text", "text": "RAW_DUPLICATE_EXCLUDED_SECRET"}],
                    "structuredContent": {"repositoryId": "offline-repo", "commitSha": "offline-commit", "tool": "query_graph",
                                          "result": {"context": context, "grounded": True, "clipped": False}}}
        def request(value):
            return {"kind": "navigation", "tool_name": "mcp__codex_apps__graphify_query_graph", "arguments": {"query": "allowed"},
                    "external_response": value, "external_elapsed_seconds": 0.01}
        row, folder, displayed = self.call(request(response))
        self.assertIn("ALLOWED_BODY", displayed)
        self.assertNotIn("EXCLUDED", displayed)
        self.assertNotIn("Preamble", displayed)
        self.assertEqual(row["graphify_display_filter"]["omitted_nodes"], 1)
        self.assertEqual(row["graphify_display_filter"]["included_nodes"], 1)
        self.assertIn("EXCLUDED_SECRET", (folder / "external_response.json").read_text())
        self.assertNotIn("EXCLUDED_SECRET", (folder / "authored_request.txt").read_text())
        for alteration in ("commit", "context", "repository"):
            altered = copy.deepcopy(response)
            if alteration == "commit":
                altered["structuredContent"]["commitSha"] = "wrong"
            elif alteration == "repository":
                altered["structuredContent"]["repositoryId"] = "wrong"
            else:
                del altered["structuredContent"]["result"]["context"]
            bad, _, text = self.call(request(altered))
            self.assertEqual(bad["returncode"], 2)
            self.assertIn("filter error", text)
            self.assertNotIn("EXCLUDED", text)
            self.assertNotIn("ALLOWED_BODY", text)
        self.finish()
        summary = self.measure()
        self.assert_clean(summary)
        self.assertEqual(summary["graphify_filter_errors"], 3)

    def test_note_stage_binds_handoff_artifact_without_public_check(self):
        self.metadata["editable_files"] = []
        self.metadata["allowed_new_helper_dirs"] = []
        self.metadata["protected_public_paths"].append("src/work.py")
        self.metadata["public_check_command"] = None
        self.limits["max_public_checks"] = 0
        self.write_metadata()
        self.start()
        self.call({"kind": "edit", "command": [sys.executable, "-c",
                  "from pathlib import Path; Path('_benchmark/work/handoff.txt').write_text('Actual bounded handoff from recorded evidence.')"]})
        self.finish()
        result = self.measure()
        self.assert_clean(result)
        self.assertEqual(result["public_check_invocations"], 0)
        self.assertFalse(result["final_public_check_matches_source"])
        receipt = json.loads((self.logs / "receipt.json").read_text())
        self.assertIn("_benchmark/work/handoff.txt", receipt["final_work_artifact_hashes"])
        (self.project / "_benchmark/work/handoff.txt").write_text("Changed after finish")
        self.assertIn("Frozen work artifacts changed after finish", self.measure()["recorder_audit_violations"])


if __name__ == "__main__":
    unittest.main()

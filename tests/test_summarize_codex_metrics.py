"""Offline patch-size regressions using temporary Git repositories and receipts.

Run with the metrics Python environment (tiktoken is required). No model,
published study data, or correctness grader is used.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SPEC = importlib.util.spec_from_file_location(
    "summarize_codex_metrics", TOOLS / "summarize_codex_metrics.py")
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)


class PatchSizeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "repo"
        (self.project / "project").mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.write_source("tracked.py", "def existing():\n    return 1\n")
        self.git("add", "project/tracked.py")
        self.git("-c", "user.name=Offline Test", "-c",
                 "user.email=offline@example.invalid", "commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.project, text=True, stderr=subprocess.PIPE)

    def write_source(self, name, text):
        (self.project / "project" / name).write_text(text, encoding="utf-8")

    def patch_size(self):
        benchmark = self.project / "_benchmark"
        benchmark.mkdir()
        paths = sorted(p.relative_to(self.project).as_posix()
                       for p in (self.project / "project").glob("*.py"))
        (benchmark / "TASK_METADATA.json").write_text(
            json.dumps({"editable_files": paths}), encoding="utf-8")
        logdir = self.root / "logs"
        # Use real recorder artifacts without executing candidate code or checks.
        for request in ({"kind": "start", "task_id": "patch_size",
                         "condition": "offline"},
                        {"kind": "finish", "completion_note": "Offline fixture"}):
            subprocess.run(
                [sys.executable, str(TOOLS / "codex_observed_tool.py"),
                 "--project", str(self.project), "--log-dir", str(logdir)],
                input=json.dumps(request), text=True, capture_output=True, check=True)
        before = self.git("status", "--porcelain")
        result = metrics.measure_task(self.project, logdir, self.base)
        self.assertEqual(result["recorder_audit_violations"], [])
        self.assertEqual(self.git("status", "--porcelain"), before)
        return result["patch_size"]

    def assert_patch(self, paths, added, deleted, new):
        result = self.patch_size()
        self.assertEqual(result["changed_files"], len(paths))
        self.assertEqual(result["paths"], paths)
        self.assertEqual(result["lines_added"], added)
        self.assertEqual(result["lines_deleted"], deleted)
        self.assertEqual(result["new_production_files"], new)

    def test_tracked_modification_counts_diff_lines(self):
        self.write_source("tracked.py",
                          "def existing():\n    value = 2\n    return value\n")
        self.assert_patch(["project/tracked.py"], 2, 1, [])

    def test_staged_new_file_counts_once(self):
        self.write_source("staged.py", "def helper():\n    return 3\n")
        self.git("add", "project/staged.py")
        self.assert_patch(["project/staged.py"], 2, 0, ["project/staged.py"])

    def test_untracked_new_file_is_included(self):
        self.write_source("untracked.py", "def helper():\n    return 3\n")
        self.assert_patch(["project/untracked.py"], 2, 0,
                          ["project/untracked.py"])

    def test_mixed_changes_preserve_both_new_file_categories(self):
        self.write_source("tracked.py",
                          "def existing():\n    value = 2\n    return value\n")
        self.write_source("staged.py", "def staged():\n    return 3\n")
        self.git("add", "project/staged.py")
        self.write_source("untracked.py",
                          "def untracked():\n    value = 4\n    return value\n")
        self.assert_patch(
            ["project/staged.py", "project/tracked.py", "project/untracked.py"],
            7, 1, ["project/staged.py", "project/untracked.py"])


if __name__ == "__main__":
    unittest.main()

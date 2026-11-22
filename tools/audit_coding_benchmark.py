#!/usr/bin/env python3
"""Regrade saved coding answers against frozen plus supplemental assertions.

This tool performs no inference. Its output must be outside the original result
directory, which is read only. It records the original scores alongside audited
scores and identifies assertions introduced after generation.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil

import coding_benchmark as benchmark


DEFAULT_CHECKS = benchmark.REPO_ROOT / "tests" / "fixtures" / "coding_additional_checks.json"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def supplement_tests(supplement: dict, tasks: dict[str, dict]) -> dict[str, list[dict]]:
    if supplement.get("schema_version") != 1:
        raise ValueError("unsupported supplemental-check schema")
    additions = {}
    for entry in supplement["checks"]:
        task_id = entry["task_id"]
        if task_id not in tasks or task_id in additions:
            raise ValueError("unknown or duplicate supplemental task: " + task_id)
        original_labels = {test["label"] for test in tasks[task_id]["tests"]}
        new_labels = set()
        for test in entry["tests"]:
            if test["label"] in original_labels or test["label"] in new_labels:
                raise ValueError("duplicate assertion label: " + test["label"])
            compile(test["code"], "<supplemental-test>", "exec")
            new_labels.add(test["label"])
        additions[task_id] = entry["tests"]
    return additions


def audit_case(original: dict, task: dict, additions: list[dict], source: Path,
               destination: Path, timeout: float) -> dict:
    destination.mkdir()
    combined = dict(task, tests=task["tests"] + additions)
    row = {
        "task_id": task["id"], "arm": original["arm"],
        "original_status": original["status"],
        "original_functional_pass": original["functional_pass"],
        "original_assertion_groups_passed": original["assertion_groups_passed"],
        "original_assertion_groups_total": original["assertion_groups_total"],
        "audited_functional_pass": False,
        "audited_assertion_groups_passed": 0,
        "audited_assertion_groups_total": len(combined["tests"]),
        "regraded_original_assertion_groups_passed": 0,
        "supplemental_assertion_groups_passed": 0,
        "supplemental_assertion_groups_total": len(additions),
        "inference_calls": 0,
    }
    generation = original["generation_process"]
    if generation["timed_out"] or generation["returncode"] != 0:
        row["audit_status"] = "original_generation_failed"
        return row
    runtime_path = source / "runtime.json"
    if not runtime_path.is_file():
        row["audit_status"] = "missing_saved_runtime_result"
        return row
    row["runtime_result_sha256"] = benchmark.sha256(runtime_path)
    raw = read_json(runtime_path)
    if raw["arm"] != original["arm"]:
        raise ValueError("saved runtime arm differs from report")
    answer = raw["answer"]
    (destination / "answer.txt").write_text(answer, encoding="utf-8")
    if raw["runtime_call_count"] == 0:
        row["audit_status"] = "no_original_model_call"
        return row
    try:
        code, extraction = benchmark.extract_code(answer, task["function"])
    except (SyntaxError, ValueError) as error:
        row.update(audit_status="invalid_code", error=str(error))
        return row
    (destination / "candidate.py").write_text(code, encoding="utf-8")
    row["extraction"] = extraction
    report = benchmark.grade_code(code, combined, destination, timeout)
    benchmark.write_json(destination / "tests.json", report)
    original_labels = {test["label"] for test in task["tests"]}
    row.update(
        audited_functional_pass=report["all_passed"],
        audited_assertion_groups_passed=report["assertion_groups_passed"],
        regraded_original_assertion_groups_passed=sum(
            test["passed"] for test in report["tests"] if test["label"] in original_labels),
        supplemental_assertion_groups_passed=sum(
            test["passed"] for test in report["tests"] if test["label"] not in original_labels),
        audit_status="passed" if report["all_passed"] else "functional_failure",
    )
    return row


def summarize(rows: list[dict], arms: list[str]) -> dict:
    summary = {}
    for arm in arms:
        selected = [row for row in rows if row["arm"] == arm]
        summary[arm] = {
            "tasks_total": len(selected),
            "original_tasks_passed": sum(row["original_functional_pass"] for row in selected),
            "audited_tasks_passed": sum(row["audited_functional_pass"] for row in selected),
            "original_assertion_groups_passed": sum(row["original_assertion_groups_passed"] for row in selected),
            "original_assertion_groups_total": sum(row["original_assertion_groups_total"] for row in selected),
            "audited_assertion_groups_passed": sum(row["audited_assertion_groups_passed"] for row in selected),
            "audited_assertion_groups_total": sum(row["audited_assertion_groups_total"] for row in selected),
            "regraded_original_assertion_groups_passed": sum(row["regraded_original_assertion_groups_passed"] for row in selected),
            "supplemental_assertion_groups_passed": sum(row["supplemental_assertion_groups_passed"] for row in selected),
            "supplemental_assertion_groups_total": sum(row["supplemental_assertion_groups_total"] for row in selected),
            "inference_calls": 0,
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--supplement", type=Path, default=DEFAULT_CHECKS)
    parser.add_argument("--original-runner", type=Path,
                        help="optional exact runner snapshot from before post-run fixes")
    parser.add_argument("--test-timeout", type=float)
    args = parser.parse_args()
    source, output = args.results.resolve(), args.output.resolve()
    if output == source or output.is_relative_to(source):
        parser.error("audit output must be outside the original result directory")
    if output.exists() and any(output.iterdir()):
        parser.error("audit output must be new or empty")
    fixture_path = source / "predeclared_tasks.json"
    fixture = benchmark.load_fixture(fixture_path)
    original = read_json(source / "report.json")
    manifest = read_json(source / "manifest.json")
    if benchmark.sha256(fixture_path) != manifest["fixture_sha256"]:
        parser.error("frozen fixture hash does not match the original manifest")
    arms = manifest["arms"]
    tasks = {task["id"]: task for task in fixture["tasks"]}
    expected = {(task_id, arm) for task_id in manifest["tasks"] for arm in arms}
    rows_by_key = {(row["task_id"], row["arm"]): row for row in original["results"]}
    if len(rows_by_key) != len(original["results"]) or set(rows_by_key) != expected:
        parser.error("original run is incomplete or contains duplicate/unexpected cases")
    supplement = read_json(args.supplement)
    additions = supplement_tests(supplement, tasks)
    timeout = args.test_timeout if args.test_timeout is not None else manifest["test_timeout_seconds"]
    if timeout <= 0:
        parser.error("test timeout must be positive")
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(fixture_path, output / "predeclared_tasks.json")
    shutil.copyfile(args.supplement, output / "additional_checks.json")
    current_runner = Path(benchmark.__file__).resolve()
    shutil.copyfile(current_runner, output / "audited_runner.py")
    original_runner_hash = None
    if args.original_runner is not None:
        original_runner_hash = benchmark.sha256(args.original_runner)
        shutil.copyfile(args.original_runner, output / "original_runner.py")
    provenance = {
        "audit_id": supplement["audit_id"], "introduced_after_generation": True,
        "reason": supplement["reason"], "inference_calls": 0,
        "source_results": str(source), "test_timeout_seconds": timeout,
        "original_report_sha256": benchmark.sha256(source / "report.json"),
        "original_manifest_sha256": benchmark.sha256(source / "manifest.json"),
        "fixture_sha256": benchmark.sha256(fixture_path),
        "additional_checks_sha256": benchmark.sha256(args.supplement),
        "original_runner_sha256": original_runner_hash,
        "audited_runner_sha256": benchmark.sha256(current_runner),
        "audit_script_sha256": benchmark.sha256(Path(__file__).resolve()),
        "interpretation": "Original scores remain the frozen-check result. Audited scores apply original plus post-run contract checks uniformly to the same saved answers. They are not a second inference experiment.",
    }
    rows = []
    for task_id in manifest["tasks"]:
        task = tasks[task_id]
        for arm in arms:
            name = task_id + "__" + arm
            row = audit_case(rows_by_key[(task_id, arm)], task, additions.get(task_id, []),
                             source / name, output / name, timeout)
            rows.append(row)
            benchmark.write_json(output / name / "audit_score.json", row)
    result = {"schema_version": 1, "provenance": provenance,
              "summary": summarize(rows, arms), "results": rows}
    benchmark.write_json(output / "audit.json", result)
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

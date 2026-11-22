#!/usr/bin/env python3
"""Join recorded CLI counters to frozen benchmark outcomes, without inference.

Usage: python tools/summarize_qwen_metrics.py --run NEW_RUN --original OLD_RUN

Creates a new metrics_summary.json; never rewrites report.json, answers or grades.
An incomplete/missing CLI receipt remains an unknown observation in the scheduled
denominator. Token counts are direct pinned-CLI counters, including stop tokens;
policy totals charge shared initial calls to each policy, physical totals once.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def same_bytes(left: Path, right: Path) -> bool:
    return left.is_file() and right.is_file() and left.read_bytes() == right.read_bytes()


def aggregate(records: list[dict]) -> dict:
    measured = [row for row in records if row["measurement_complete"]]
    return {
        "scheduled_calls": len(records), "measured_calls": len(measured),
        "unknown_calls": len(records) - len(measured),
        "complete_counter_coverage": len(measured) == len(records),
        "prompt_tokens_evaluated": sum(row["prompt_tokens_evaluated"] for row in measured),
        "generated_tokens_including_stop": sum(row["generated_tokens_including_stop"] for row in measured),
        "total_tokens": sum(row["total_tokens"] for row in measured),
        "prompt_evaluation_seconds": sum(row["prompt_evaluation_seconds"] for row in measured),
        "generation_seconds_from_cli": sum(row["generation_seconds_from_cli"] for row in measured),
        "wrapper_wall_seconds": sum(row["wrapper_wall_seconds"] for row in measured),
        "child_user_cpu_seconds": sum(row["child_user_cpu_seconds"] for row in measured),
        "child_system_cpu_seconds": sum(row["child_system_cpu_seconds"] for row in measured),
        "peak_child_rss_kib": max((row["peak_child_rss_kib"] for row in measured), default=None),
        "peak_aggregate_rss_kib_sampled": max(
            (row["peak_aggregate_rss_kib_sampled"] or 0 for row in measured), default=None),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run, original = args.run.resolve(), args.original.resolve()
    output = args.output or run / "metrics_summary.json"
    if output.exists():
        parser.error("output already exists; preserve the prior analysis or choose a new path")
    report, prior = load(run / "report.json"), load(original / "report.json")
    protocol = load(run / "metrics_protocol.json")
    prior_attempts = {row["id"]: row for row in prior["attempts"]}
    receipts = collections.defaultdict(list)
    issues = []
    for path in sorted((run / "cli_metrics").glob("*/invocation.json")):
        invocation = load(path)
        final = path.with_name("metrics.json")
        receipts[invocation["attempt_label"]].append((path, load(final) if final.exists() else None))
    records = []
    for attempt in report["attempts"]:
        identifier = attempt["id"]
        directory = run / identifier
        runtime = load(directory / "runtime.json") if (directory / "runtime.json").exists() else {}
        matches = receipts.pop(identifier, [])
        binding = len(matches) == 1
        receipt_path, metrics = matches[0] if binding else (None, None)
        complete = bool(metrics and metrics["returncode"] == 0 and
                        metrics["counters"]["valid_single_completion"])
        errors = []
        if not binding:
            errors.append("Expected one CLI invocation for this one-call attempt")
        if metrics:
            for name, value in metrics["artifacts"].items():
                if sha(receipt_path.parent / name) != value["sha256"]:
                    errors.append("Raw artifact hash mismatch: " + name)
            captures = {row["kind"]: row for row in metrics["input_files"]}
            for capture in captures.values():
                if sha(receipt_path.parent / capture["captured_path"]) != capture["sha256"]:
                    errors.append("Input snapshot hash mismatch: " + capture["kind"])
            # The direct harness supplies one user message. LlamaCppRuntime
            # writes that message unchanged; it does not append a newline.
            expected_prompt = runtime.get("prompt", "").encode("utf-8")
            if "prompt" not in captures or (receipt_path.parent / captures["prompt"]["captured_path"]).read_bytes() != expected_prompt:
                errors.append("Captured runtime prompt does not match the direct API prompt")
            if "system" not in captures:
                errors.append("Missing exact system-file capture")
            if metrics["wrapper_sha256"] != protocol["wrapper_sha256"]:
                errors.append("Wrapper hash differs from pre-run freeze")
            if metrics["real_cli_sha256"] != protocol["real_cli_sha256"]:
                errors.append("Real CLI hash differs from pre-run freeze")
            expected_command = [protocol["real_cli"], "--seed", "42", "-t", "4", "-tb", "4", "-ngl", "0"]
            expected_command += [value for value in metrics["incoming_arguments"] if value != "--log-disable"]
            expected_command += ["--perf", "--verbosity", "3", "--log-file", str(receipt_path.parent / "llama.log")]
            if metrics["executed_command"] != expected_command:
                errors.append("Executed arguments differ from frozen logging-only transformation")
            if metrics["counters"]["initial_slot_tokens"] != 0:
                errors.append("Fresh empty prompt-cache state not observed")
        same_prior = identifier in prior_attempts
        answer_equal = same_prior and same_bytes(directory / "answer.txt", original / identifier / "answer.txt")
        prompt_equal = same_prior and same_bytes(directory / "prompt.txt", original / identifier / "prompt.txt")
        same_outcomes = same_prior and all(
            [(row["label"], row["passed"]) for row in attempt[kind]["tests"]] ==
            [(row["label"], row["passed"]) for row in prior_attempts[identifier][kind]["tests"]]
            for kind in ("public", "hidden"))
        if errors:
            issues.append({"attempt": identifier, "issues": errors})
            complete = False
        row = {"attempt": identifier, "task": attempt["task_id"], "kind": attempt["kind"],
               "measurement_complete": complete, "measurement_issues": errors,
               "metrics_path": str(receipt_path.with_name("metrics.json")) if metrics else None,
               "metrics_sha256": sha(receipt_path.with_name("metrics.json")) if metrics else None,
               "prompt_byte_equal_original": prompt_equal, "answer_byte_equal_original": answer_equal,
               "saved_check_outcomes_equal_original": same_outcomes,
               "runtime_calls_started": attempt["runtime_calls_started"],
               "outer_generation_seconds": attempt["generation_process"]["elapsed_seconds"],
               "output_ceiling": attempt["declared_output_ceiling"]}
        if complete:
            counters, resources = metrics["counters"], metrics["resources"]
            row.update(
                prompt_tokens_evaluated=counters["prompt_tokens_evaluated"],
                generated_tokens_including_stop=counters["generated_tokens_including_stop"],
                total_tokens=counters["total_evaluated_plus_generated_tokens"],
                prompt_evaluation_seconds=counters["prompt_evaluation_ms"] / 1000,
                generation_seconds_from_cli=counters["generation_ms"] / 1000,
                wrapper_wall_seconds=metrics["elapsed_seconds"],
                child_user_cpu_seconds=resources["user_cpu_seconds"],
                child_system_cpu_seconds=resources["system_cpu_seconds"],
                peak_child_rss_kib=resources["wait4_maxrss_kib_largest_process"],
                peak_aggregate_rss_kib_sampled=resources["peak_aggregate_rss_kib_sampled"],
                max_processes_observed=resources["max_processes_observed"],
                api_answer_bytes=(directory / "answer.txt").stat().st_size if (directory / "answer.txt").is_file() else None,
                api_answer_sha256=sha(directory / "answer.txt") if (directory / "answer.txt").is_file() else None,
            )
        records.append(row)
    if receipts:
        issues.append({"unexpected_attempt_labels": sorted(receipts)})
    by_attempt = {row["attempt"]: row for row in records}
    policies = {}
    for policy in report["manifest"]["policies"]:
        selected = [row for row in report["results"] if row["policy"] == policy]
        charged = [by_attempt[identifier] for row in selected for identifier in row["policy_attempts"]]
        policies[policy] = {**aggregate(charged),
            "scheduled_tasks": len(selected), "full_passes": sum(row["full_pass"] for row in selected),
            "public_groups_passed": sum(row["public_groups_passed"] for row in selected),
            "hidden_groups_passed": sum(row["hidden_groups_passed"] for row in selected),
            "public_groups_total": sum(row["public_groups_total"] for row in selected),
            "hidden_groups_total": sum(row["hidden_groups_total"] for row in selected),
            "repairs": sum(row["repair_performed"] for row in selected),
            "outer_generation_seconds": sum(row["policy_generation_wall_seconds"] for row in selected)}
    common = ["fixture_sha256", "runner_sha256", "controller_sha256", "grading_helper_sha256",
              "binary_sha256", "model_sha256", "order", "temperature", "context_size",
              "initial_cap", "repair_cap", "direct_control_cap", "candidate_envelope"]
    common_equal = all(report["manifest"][key] == prior["manifest"][key] for key in common)
    result = {
        "schema_version": 1, "analyzed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "run": str(run), "original_run": str(original), "analysis_model_calls": 0,
        "candidate_executions": 0, "rescoring": False, "output_transformations": False,
        "report_sha256": sha(run / "report.json"), "original_report_sha256": sha(original / "report.json"),
        "wrapper_sha256": protocol["wrapper_sha256"], "unchanged_common_input_keys": common,
        "common_inputs_equal_original": common_equal,
        "attempt_set_equal_original": set(by_attempt) == set(prior_attempts),
        "all_prompts_byte_equal_original": all(row["prompt_byte_equal_original"] for row in records),
        "all_answers_byte_equal_original": all(row["answer_byte_equal_original"] for row in records),
        "all_saved_check_outcomes_equal_original": all(row["saved_check_outcomes_equal_original"] for row in records),
        "binding_issues": issues, "physical": aggregate(records), "policies": policies,
        "attempts": records,
        "metric_definitions": {
            "prompt_tokens_evaluated": "Exact stats.n_prompt_processed count, including system/chat-template tokens; empty initial slot observed per call.",
            "generated_tokens_including_stop": "Exact stats.n_gen count; includes sampled terminal/special tokens, not just visible code tokens.",
            "total_tokens": "Sum of the two direct integer counters; no estimate from speed or output characters.",
            "outer_generation_seconds": "Frozen controller process interval, including Cognos, wrapper and model startup/cleanup.",
            "wrapper_wall_seconds": "Wrapper-observed child lifecycle plus capture/measurement work before final receipt write and stdout replay.",
            "child_cpu": "POSIX wait4 user/system CPU charged to the CLI child and waited descendants.",
            "peak_child_rss_kib": "Linux wait4 high-water RSS. Pinned CLI hosts its server in a thread; outer Cognos/Python memory excluded.",
            "sampled_rss": "50ms /proc process-tree observations, which may miss brief peaks.",
            "policy_accounting": "Each policy is charged its shared initial plus its own selected conditional repair/control; physical totals count executions once.",
            "quality": "Original fixed public/private checker outcomes of this repeat, without post-hoc repair or rescoring.",
        },
        "limitations": [
            "Instrumentation changes observation overhead; elapsed time is not streaming latency or isolated-host speed.",
            "Finish reason and API billing tokens remain unavailable; stop tokens are included in the CLI generation counter.",
            "Counts from these repeats do not retroactively create exact usage observations for the original calls.",
            "A forced kill can preserve raw/invocation files without a final counter receipt; such observations remain unknown.",
        ],
    }
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "physical": result["physical"],
                      "common_inputs_equal_original": common_equal,
                      "all_answers_byte_equal_original": result["all_answers_byte_equal_original"],
                      "binding_issues": issues, "policies": policies}, indent=2))
    return 0 if not issues and common_equal and result["physical"]["complete_counter_coverage"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

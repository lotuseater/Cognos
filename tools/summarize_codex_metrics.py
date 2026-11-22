#!/usr/bin/env python3
"""Audit frozen observable Codex records; native model token usage stays null."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import tiktoken


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def measure_task(project: Path, logdir: Path, base_commit: str | None = None,
                 max_operations=20, max_seconds=360):
    """Read-only audit. Token values are observable text volumes, not API usage."""
    state = read(logdir/"state.json")
    receipt = read(project/"_benchmark/work/receipt.json")
    journal = [json.loads(x) for x in (logdir/"journal.jsonl").read_text().splitlines()]
    enc = tiktoken.get_encoding("o200k_base")
    violations, previous = [], None
    checks = 0

    def check(value, message):
        nonlocal checks
        checks += 1
        if not value:
            violations.append(message)

    check(bool(state.get("finished")) and bool(receipt.get("frozen")), "Unfrozen stage")
    check(len(journal) == state["records"], "Journal count mismatch")
    check(receipt["operation_log"] == journal, "Receipt/journal mismatch")
    for index, row in enumerate(journal, 1):
        folder = logdir/("operation_%03d" % index)
        record = folder/"record.json"
        check(read(record) == row, f"Record/journal mismatch {index}")
        check(row["sequence"] == index, f"Sequence mismatch {index}")
        check(row["previous_record_sha256"] == previous, f"Hash-chain mismatch {index}")
        previous = digest(record)
        for name, field in [("request.json", "request_sha256"),
                            ("returned_text.txt", "returned_text_sha256"),
                            ("raw_output.txt", "raw_output_sha256")]:
            check(digest(folder/name) == row[field], f"{name} digest mismatch {index}")
        req = read(folder/"request.json")
        req.pop("external_response", None)
        request_text = json.dumps(req, ensure_ascii=False, separators=(",", ":"))
        check(len(enc.encode(request_text, disallowed_special=())) == row["request_text_tokens_o200k"],
              f"Request text count mismatch {index}")
        check(len(enc.encode((folder/"returned_text.txt").read_text(), disallowed_special=())) == row["returned_text_tokens_o200k"],
              f"Returned text count mismatch {index}")
        check(all(row.get(k) is None for k in ("model_input_tokens", "model_output_tokens", "reasoning_tokens")),
              f"Native usage incorrectly populated {index}")
        for name, field in [("stdout.bytes", "stdout_bytes_sha256"), ("stderr.bytes", "stderr_bytes_sha256")]:
            if row.get(field) is not None:
                check(digest(folder/name) == row[field], f"Raw subprocess bytes mismatch {index}")
    check(previous == state["previous_record_sha256"], "Final chain mismatch")
    accepted = [r for r in journal if r["substantive"] and not r["rejected"]]
    check(len(accepted) == state["operation_count"], "Operation count mismatch")
    check(sum(r["controlling_public_check"] and not r["rejected"] for r in journal) == state["public_check_count"],
          "Public count mismatch")
    check(state["final_source_hashes"] == receipt["final_source_hashes"], "Source receipt mismatch")
    for rel, value in state["final_source_hashes"].items():
        check((project/rel).is_file() and digest(project/rel) == value, "Frozen source changed: " + rel)
    public = [r for r in journal if r["controlling_public_check"]]
    last = public[-1] if public else None
    bound = bool(last and (last.get("public_result") or {}).get("fully_passing")
                 and last["source_unchanged_during_public_check"]
                 and last["source_hashes_at_public_check"] == state["final_source_hashes"])
    check(bound == receipt["final_public_check_matches_source"], "Public binding summary mismatch")
    metrics = {
        "task_id": state["task_id"], "condition": state["condition"],
        "utc_start": state["started_at_utc"], "utc_end": state["finished_at_utc"],
        "elapsed_seconds": state["final_elapsed_seconds"],
        "recorded_operation_seconds": sum(r["operation_wall_seconds"] for r in journal),
        "external_tool_seconds": sum(r.get("external_tool_wall_seconds") or 0 for r in journal),
        "substantive_operations": state["operation_count"],
        "attempted_substantive_operations": sum(r["substantive"] for r in journal),
        "operation_kinds": dict(collections.Counter(r["kind"] for r in accepted)),
        "public_check_invocations": state["public_check_count"],
        "failed_operations": sum(r["returncode"] != 0 for r in journal),
        "failed_public_checks": sum(r["controlling_public_check"] and r["returncode"] != 0 for r in journal),
        "timeouts": sum(r["timed_out"] for r in journal),
        "rejected_operations": sum(bool(r["rejected"]) for r in journal),
        "validation_errors": sum(bool(r["validation_error"]) for r in journal),
        "truncated_responses": sum(r["returned_output_truncated"] for r in journal),
        "request_text_tokens_o200k": sum(r["request_text_tokens_o200k"] for r in journal),
        "returned_text_tokens_o200k": sum(r["returned_text_tokens_o200k"] for r in journal),
        "model_input_tokens": None, "model_output_tokens": None, "reasoning_tokens": None,
        "token_scope": "Observable serialized task-tool requests and exact returned text only; not native, billing or complete conversation usage",
        "final_public_check_matches_source": bound,
        "budget_compliant": state["operation_count"] <= max_operations and state["final_elapsed_seconds"] <= max_seconds and state["public_check_count"] <= 3,
        "budget": {"operations": max_operations, "seconds": max_seconds, "public_checks": 3},
        "recorder_audit_checks": checks, "recorder_audit_violations": violations,
        "receipt_sha256": digest(project/"_benchmark/work/receipt.json"),
        "journal_sha256": digest(logdir/"journal.jsonl"),
        "completion_note": receipt["completion_note"],
    }
    if base_commit:
        raw = subprocess.check_output(["git", "diff", "--numstat", "--no-renames", base_commit], cwd=project, text=True)
        scope = set(state["final_source_hashes"])
        original = set(subprocess.check_output(["git", "ls-tree", "-r", "--name-only", base_commit], cwd=project, text=True).splitlines())
        files, added, deleted = [], 0, 0
        for line in raw.splitlines():
            a, d, path = line.split("\t", 2)
            if path in scope or (path in original and path.startswith("project/")):
                files.append(path)
                added += int(a) if a.isdigit() else 0
                deleted += int(d) if d.isdigit() else 0
        new = sorted(scope-original)
        for path in new:
            # Git already counts staged new files; only untracked files need
            # their complete line count added here.
            if path not in files:
                files.append(path)
                added += len((project/path).read_text().splitlines())
        metrics["patch_size"] = {"changed_files": len(set(files)), "paths": sorted(set(files)),
                                  "lines_added": added, "lines_deleted": deleted,
                                  "new_production_files": new,
                                  "interpretation": "Descriptive size, not a maintainability or quality score"}
    return metrics


SUM_FIELDS = ["elapsed_seconds", "recorded_operation_seconds", "external_tool_seconds",
              "substantive_operations", "attempted_substantive_operations", "public_check_invocations",
              "failed_operations", "failed_public_checks", "timeouts", "rejected_operations",
              "truncated_responses", "request_text_tokens_o200k", "returned_text_tokens_o200k"]


def aggregate(rows):
    out = {k: sum(r[k] for r in rows) for k in SUM_FIELDS}
    out.update(scheduled_tasks=len(rows), median_task_seconds=statistics.median(r["elapsed_seconds"] for r in rows),
               final_public_bindings=sum(r["final_public_check_matches_source"] for r in rows),
               budget_compliant_tasks=sum(r["budget_compliant"] for r in rows),
               recorder_audit_checks=sum(r["recorder_audit_checks"] for r in rows),
               recorder_audit_violations=sum(len(r["recorder_audit_violations"]) for r in rows),
               model_input_tokens=None, model_output_tokens=None, reasoning_tokens=None)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--control", required=True, type=Path)
    p.add_argument("--assessment", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    # Navigation repetition entry point. Broader collector imports measure_task.
    assessment = read(args.assessment/"summary.json")
    tasks, totals = [], {}
    for condition in ("baseline", "graphify", "serena", "contracts"):
        cfg = read(args.control/(condition+"_config.json"))
        root = Path(cfg["condition_root"])
        preparation = read(root.parent/"preparation_receipt.json")
        initial = {r["task"]: r["local_initial_commit"] for r in preparation["copies"] if r["condition"] == condition}
        final = read(root/"FINAL.json")
        for task in cfg["task_order"]:
            m = measure_task(Path(cfg["task_paths"][task]), Path(cfg["log_paths"][task]), initial[task])
            result = next(r for r in assessment["results"] if r["condition"] == condition and r["task"] == task)
            m["correctness"] = {k: result[k] for k in ("groups_passed", "groups_total", "valid_functional_pass", "source_integrity_pass")}
            m["final_manifest_path"] = str(root/"FINAL.json")
            tasks.append(m)
        rows = [r for r in tasks if r["condition"] == condition]
        totals[condition] = aggregate(rows)
        totals[condition]["correctness"] = assessment["summary"][condition]
        totals[condition]["final_manifest"] = final
    result = {"schema_version":1, "summary":totals, "tasks":tasks,
              "measurement_scope":"Fresh instrumented repeat; observable tool text volumes are not native Codex usage",
              "model_input_tokens":None,"model_output_tokens":None,
              "setup_and_inference_between_task_stages_included":False,
              "tool_text_counting":"tiktoken0.12.0/o200k_base; counts are incremental observed text, not replayed context tokens",
              "limitations":["Shared host, one context per condition, inherited model configuration, no native usage metadata",
                             "Failed commands remain in counts; not every nonzero code is an agent error (e.g. expected diagnostic failures)",
                             "Any outside-recorder launch failures are disclosed in final manifests, with their delay included in the task clock where applicable"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({c:{k:v for k,v in d.items() if k not in {"final_manifest"}} for c,d in totals.items()},indent=2))


if __name__ == "__main__":
    main()

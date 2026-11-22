#!/usr/bin/env python3
"""Audit multistep evidence and aggregate every supplied (charged) stage row.

The primary output measure is authored_output_tokens_o200k. It counts each
canonical recorded request once, with external_response excluded. Received
returned text is a separate diagnostic and MUST NOT be added to authored output.
Native input, output and reasoning usage stay null. Public success is a limited
observation and never substitutes for independently assessed task correctness.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
from pathlib import Path
import statistics
import subprocess

import tiktoken

import codex_multistep_tool as recorder


def read(path: Path):
    return recorder.parse_json(Path(path).read_bytes())


def digest(path: Path):
    return recorder.sha(Path(path).read_bytes())


def measure_task(project: Path, logdir: Path, base_commit: str | None = None,
                 max_operations=40, max_seconds=600, max_public_checks=4,
                 return_chars=24000):
    """Read-only hash/count/provenance audit; no checker or candidate execution.

    Unfinished logs remain chargeable: their elapsed_seconds is explicitly the
    observed lower bound through the last recorded operation, not an invented
    completion time. Every provided row is included by aggregate().
    """
    project, logdir = Path(project).resolve(), Path(logdir).resolve()
    if tiktoken.__version__ != recorder.TIKTOKEN_VERSION:
        raise RuntimeError("Auditing requires tiktoken==" + recorder.TIKTOKEN_VERSION)
    enc = tiktoken.get_encoding(recorder.ENCODING)
    state = read(logdir / "state.json")
    journal_bytes = (logdir / "journal.jsonl").read_bytes()
    journal_lines = journal_bytes.splitlines(keepends=True)
    journal = [recorder.parse_json(line) for line in journal_lines]
    receipt_path = logdir / "receipt.json"
    receipt = read(receipt_path) if receipt_path.exists() else {}
    binding = state["task_binding"]
    limits = binding["limits"]
    violations, checks = [], 0
    verified_blobs = set()

    def check(value, message):
        nonlocal checks
        checks += 1
        if not value:
            violations.append(message)
        return bool(value)

    def file_data(path, label):
        try:
            return path.read_bytes()
        except OSError as exc:
            check(False, label + ": " + str(exc))
            return b""

    def verify_snapshot(value, label):
        if not check(isinstance(value, dict), "Invalid snapshot map: " + label):
            return
        for rel, expected in value.items():
            try:
                check(recorder.safe_relative(rel) == rel, "Noncanonical snapshot path: " + label + "/" + rel)
            except (TypeError, ValueError):
                check(False, "Unsafe snapshot path: " + label)
            if not check(isinstance(expected, str) and len(expected) == 64
                         and all(c in "0123456789abcdef" for c in expected),
                         "Invalid snapshot hash: " + label + "/" + rel):
                continue
            if expected not in verified_blobs:
                data = file_data(logdir / "blobs" / expected, "Missing evidence blob " + expected)
                check(recorder.sha(data) == expected, "Evidence blob digest mismatch: " + expected)
                verified_blobs.add(expected)

    def count(text):
        return len(enc.encode(text, disallowed_special=()))

    check(state.get("schema_version") == recorder.SCHEMA_VERSION, "State schema mismatch")
    check(state["project"] == str(project) == binding["project"], "Project binding mismatch")
    check(state["task_id"] == binding["task_id"] and state["condition"] == binding["condition"], "Task binding mismatch")
    expected_limits = {"operations": max_operations, "seconds": max_seconds,
                       "public_checks": max_public_checks, "return_chars": return_chars}
    check(limits == expected_limits, "Frozen budget differs from expected audit budget")
    check(bool(journal) and journal[0].get("kind") == "start", "Missing first start record")
    if journal:
        check(journal[0].get("task_binding") == binding, "State/start binding mismatch")
        check(journal[0]["started_monotonic"] == state["started_monotonic"]
              and journal[0]["started_at_utc"] == state["started_at_utc"], "Task start time mismatch")
    check(len(journal) == state["records"], "Journal record count mismatch")
    check(digest(Path(recorder.__file__)) == binding["recorder_sha256"], "Recorder differs from frozen source hash")
    check(all(key in state and state[key] is None for key in recorder.NATIVE_FIELDS), "Native state usage populated or omitted")
    verify_snapshot(binding["initial_source_hashes"], "initial source")
    verify_snapshot(binding["initial_protected_hashes"], "initial protected")
    metadata_hash = binding["initial_protected_hashes"].get("_benchmark/TASK_METADATA.json")
    if check(metadata_hash is not None, "Initial task metadata is not protected"):
        try:
            metadata = read(logdir / "blobs" / metadata_hash)
            paths, directories = recorder.source_spec(metadata)
            check(paths == binding["source_paths"] and directories == binding["source_helper_dirs"], "Metadata/source-scope mismatch")
            protected = sorted({"_benchmark/TASK_METADATA.json", *metadata.get("protected_public_paths", [])})
            check(protected == binding["protected_public_paths"], "Metadata/protected-scope mismatch")
            check(metadata.get("public_check_command") == binding["public_check_command"], "Metadata/checker-command mismatch")
            scope = metadata.get("graphify_scope")
            if scope is not None:
                scope = {"repository_id": scope["repository_id"], "commit_sha": scope["commit_sha"],
                         "allowed_paths": sorted(set(scope["allowed_paths"]))}
            check(scope == binding.get("graphify_scope"), "Metadata/Graphify-scope mismatch")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            check(False, "Cannot audit initial metadata: " + str(exc))
    previous, previous_finished = None, state["started_monotonic"]
    operations, public_budget = 0, 0
    primary_by_kind, returned_by_kind = collections.Counter(), collections.Counter()
    public_successes, executed_public, requested_public = [], [], []
    for index, row in enumerate(journal, 1):
        label = str(index)
        folder = logdir / ("operation_%03d" % index)
        record_bytes = file_data(folder / "record.json", "Missing record " + label)
        try:
            check(recorder.parse_json(record_bytes) == row, "Record/journal mismatch " + label)
        except (ValueError, UnicodeError):
            check(False, "Unparseable record " + label)
        check(record_bytes == recorder.canonical(row) + b"\n" == journal_lines[index-1], "Noncanonical record/journal bytes " + label)
        check(row["sequence"] == index, "Sequence mismatch " + label)
        check(row["previous_record_sha256"] == previous, "Hash-chain mismatch " + label)
        previous = recorder.sha(record_bytes)
        check(row["schema_version"] == recorder.SCHEMA_VERSION, "Record schema mismatch " + label)
        check(row["task_id"] == state["task_id"] and row["condition"] == state["condition"], "Record identity mismatch " + label)
        check(row["encoding"] == recorder.ENCODING and row["tiktoken_version"] == recorder.TIKTOKEN_VERSION, "Tokenizer provenance mismatch " + label)
        check(row["measurement_scope"] == recorder.AUTHOR_SCOPE, "Authored-text scope mismatch " + label)
        check(row["recorder_sha256"] == binding["recorder_sha256"], "Record source binding mismatch " + label)
        check(all(key in row and row[key] is None for key in recorder.NATIVE_FIELDS), "Native record usage populated or omitted " + label)
        data = {}
        for name, info in row["artifacts"].items():
            if not check(Path(name).name == name and name not in {".", ".."}, "Unsafe artifact name " + label):
                continue
            data[name] = file_data(folder / name, "Missing artifact " + label + "/" + name)
            check(recorder.sha(data[name]) == info["sha256"], "Artifact digest mismatch " + label + "/" + name)
            check(len(data[name]) == info["bytes"], "Artifact byte count mismatch " + label + "/" + name)
        expected_artifacts = {"request.json", "authored_request.txt", "stdout.bytes", "stderr.bytes",
                              "stdout.txt", "stderr.txt", "raw_output.txt", "returned_text.txt"}
        try:
            request = recorder.parse_json(data.get("request.json", b""))
            authored = dict(request)
            authored.pop("external_response", None)
            authored_bytes = recorder.canonical(authored)
        except (ValueError, TypeError, UnicodeError) as exc:
            check(False, "Invalid recorded request " + label + ": " + str(exc))
            request, authored_bytes = {}, b""
        check(row["kind"] == request.get("kind"), "Request kind mismatch " + label)
        check(row["purpose"] == request.get("purpose"), "Request purpose mismatch " + label)
        if row["kind"] not in {"start", "note", "finish"} and "external_response" not in request:
            check(row["command"] == request.get("command"), "Recorded command mismatch " + label)
        if row["kind"] == "start":
            check(request.get("task_id") == state["task_id"] and request.get("condition") == state["condition"], "Start request identity mismatch")
        if "external_response" in request:
            expected_artifacts.add("external_response.json")
            check(data.get("external_response.json") == recorder.canonical(request["external_response"]) + b"\n", "External response bytes mismatch " + label)
        if row["kind"] == "note" and isinstance(request.get("text"), str):
            expected_artifacts.add("note.txt")
            check(data.get("note.txt") == request["text"].encode(), "Narrative note mismatch " + label)
        if row["kind"] == "finish" and isinstance(request.get("final_report"), str):
            expected_artifacts.add("final_report.txt")
            check(data.get("final_report.txt") == request["final_report"].encode(), "Final report text mismatch " + label)
        if row.get("graphify_display_filter") is not None:
            expected_artifacts.add("filtered_external_display.txt")
        check(set(row["artifacts"]) == expected_artifacts, "Artifact manifest mismatch " + label)
        check(data.get("authored_request.txt") == authored_bytes, "Canonical authored request mismatch " + label)
        check(row["request_sha256"] == recorder.sha(data.get("request.json", b"")), "Raw request digest mismatch " + label)
        check(row["authored_request_sha256"] == recorder.sha(authored_bytes), "Authored request digest mismatch " + label)
        authored_text = authored_bytes.decode()
        check(row["authored_output_tokens_o200k"] == count(authored_text), "Authored output token count mismatch " + label)
        check(row["authored_request_bytes"] == len(authored_bytes), "Authored byte count mismatch " + label)
        check(row["authored_request_characters"] == len(authored_text), "Authored character count mismatch " + label)
        # Charge the re-encoded raw request, even when its recorded count was altered.
        primary_by_kind[row["kind"]] += count(authored_text)
        stdout = data.get("stdout.bytes", b"").decode("utf-8", errors="replace")
        stderr = data.get("stderr.bytes", b"").decode("utf-8", errors="replace")
        check(data.get("stdout.txt") == stdout.encode(), "Stdout decode mismatch " + label)
        check(data.get("stderr.txt") == stderr.encode(), "Stderr decode mismatch " + label)
        raw = stdout + ("\n[stderr]\n" + stderr if stderr else "")
        check(data.get("raw_output.txt") == raw.encode(), "Raw stdout/stderr composition mismatch " + label)
        display, truncated = recorder.render_returned(index, row["kind"], row["returncode"], row["timed_out"], raw,
                                                     limits["return_chars"], folder / "raw_output.txt")
        returned = data.get("returned_text.txt", b"").decode("utf-8", errors="replace")
        check(returned == display, "Exact returned display mismatch " + label)
        check(row["returned_output_truncated"] == truncated, "Truncation flag mismatch " + label)
        check(row["raw_output_characters"] == len(raw), "Raw output character count mismatch " + label)
        check(row["returned_text_characters"] == len(returned) <= limits["return_chars"], "Returned character count/limit mismatch " + label)
        check(row["returned_text_tokens_o200k"] == count(returned), "Returned text token count mismatch " + label)
        returned_by_kind[row["kind"]] += count(returned)
        if row["output_origin"] == "external_response":
            if binding.get("graphify_scope") is not None:
                expected_display, filter_info = recorder.graphify_display(request["external_response"], binding["graphify_scope"], request["tool_name"])
                check(row["graphify_display_filter"] == filter_info, "Graphify filter metadata mismatch " + label)
                check(data.get("filtered_external_display.txt") == expected_display.encode(), "Graphify filtered artifact mismatch " + label)
                expected_policy = filter_info["policy"]
                if filter_info["error"]:
                    check(row["returncode"] != 0, "Graphify filter failure was presented as success " + label)
            else:
                expected_display, expected_policy = recorder.external_display(request["external_response"])
            check(stdout == expected_display and stderr == "", "External display mismatch " + label)
            check(row["external_display_policy"] == expected_policy, "External display policy mismatch " + label)
        timing_fields = ("started_monotonic", "finished_monotonic", "elapsed_at_start_seconds",
                         "elapsed_at_finish_seconds", "operation_wall_seconds")
        valid_times = all(isinstance(row.get(k), (float, int)) and math.isfinite(row[k]) and row[k] >= 0 for k in timing_fields)
        if check(valid_times, "Invalid timing values " + label):
            check(row["started_monotonic"] >= previous_finished, "Overlapping/backward recorded time " + label)
            check(abs(row["operation_wall_seconds"] - (row["finished_monotonic"] - row["started_monotonic"])) < 1e-6, "Operation duration mismatch " + label)
            check(abs(row["elapsed_at_start_seconds"] - (row["started_monotonic"] - state["started_monotonic"])) < 1e-6, "Task start offset mismatch " + label)
            check(abs(row["elapsed_at_finish_seconds"] - (row["finished_monotonic"] - state["started_monotonic"])) < 1e-6, "Task finish offset mismatch " + label)
            previous_finished = row["finished_monotonic"]
        check(row["substantive"] == (row["kind"] not in {"start", "finish"}), "Substantive classification mismatch " + label)
        is_public = row["kind"] == "test" and request.get("controlling_public_check") is True
        check(row["controlling_public_check"] == is_public, "Public-check classification mismatch " + label)
        expected_rejection = None
        if row["substantive"] and operations >= limits["operations"]:
            expected_rejection = "substantive_operation_limit"
        elif row["substantive"] and row["elapsed_at_start_seconds"] >= limits["seconds"]:
            expected_rejection = "task_elapsed_time_limit"
        elif is_public and public_budget >= limits["public_checks"]:
            expected_rejection = "public_check_invocation_limit"
        check(row["rejected"] == expected_rejection, "Budget rejection mismatch " + label)
        if row["invocation_limits"] != limits:
            check(bool(row["validation_error"]), "Changed invocation budget not rejected " + label)
        if row["rejected"] or row["validation_error"]:
            check(not row["subprocess_executed"] and row["output_origin"] == "recorder_status" and row["returncode"] == 2, "Rejected/invalid request executed " + label)
        if row["substantive"] and not row["rejected"]:
            operations += 1
            public_budget += is_public
        check(row["public_check_executed"] == bool(is_public and row["subprocess_executed"]), "Public execution flag mismatch " + label)
        check(not row["snapshot_errors"], "Source/protected snapshot errors " + label)
        if is_public:
            requested_public.append(row)
            for field in ("source_hashes_at_public_check", "source_hashes_after_public_check",
                          "protected_hashes_before_public_check", "protected_hashes_after_public_check"):
                verify_snapshot(row[field], label + "/" + field)
            intact = bool(not row["snapshot_errors"] and row["protected_hashes_before_public_check"]
                          == row["protected_hashes_after_public_check"] == binding["initial_protected_hashes"])
            unchanged = bool(not row["snapshot_errors"] and row["source_hashes_at_public_check"] == row["source_hashes_after_public_check"])
            check(row["protected_public_inputs_intact"] == intact, "Public protected binding mismatch " + label)
            check(row["source_unchanged_during_public_check"] == unchanged, "Public source stability mismatch " + label)
            if row["public_check_executed"]:
                executed_public.append(row)
                check(request.get("command") == binding["public_check_command"] and binding["public_check_command"] is not None
                      and request.get("cwd", ".") == "." and "external_response" not in request, "Executed undeclared public command " + label)
                check(row["protected_hashes_before_public_check"] == binding["initial_protected_hashes"], "Executed checker with changed protected inputs " + label)
                parsed_result = recorder.public_result(stdout)
            else:
                parsed_result = None
            check(row["public_result"] == parsed_result, "Public result differs from exact raw stdout " + label)
            successful = bool(row["public_check_executed"] and row["returncode"] == 0 and not row["timed_out"]
                              and parsed_result and parsed_result.get("fully_passing") is True and intact and unchanged)
            check(row["successful_public_check"] == successful, "Public success classification mismatch " + label)
            if successful:
                public_successes.append(row)
        else:
            check(not row["successful_public_check"] and row["public_result"] is None, "Nonpublic request classified as passing " + label)
    check(previous == state["previous_record_sha256"], "Final record chain mismatch")
    check(operations == state["operation_count"], "State operation count mismatch")
    check(public_budget == state["public_check_count"], "State public budget count mismatch")
    finished = bool(state["finished"])
    check(finished and receipt.get("frozen") is True, "Unfrozen or missing final receipt")
    final_bound, last_public_sequence = False, None
    final_report = None
    if finished:
        finish = journal[-1]
        check(finish["kind"] == "finish" and not finish["validation_error"] and not finish["rejected"], "Invalid final record")
        for field in ("final_source_hashes", "final_protected_hashes", "final_work_artifact_hashes"):
            verify_snapshot(state[field], field)
            check(state[field] == finish.get(field) == receipt.get(field), "Final snapshot/receipt mismatch: " + field)
        try:
            current = recorder.source_hashes(project, binding["source_paths"], binding["source_helper_dirs"])
            current_protected = recorder.protected_hashes(project, binding["protected_public_paths"])
            check(current == state["final_source_hashes"], "Frozen source changed after finish")
            check(current_protected == state["final_protected_hashes"] == binding["initial_protected_hashes"], "Protected task inputs changed")
            check(recorder.work_artifact_hashes(project) == state["final_work_artifact_hashes"], "Frozen work artifacts changed after finish")
        except (OSError, ValueError) as exc:
            check(False, "Cannot verify final files: " + str(exc))
        final_bound, last_public_sequence = recorder.final_public_binding(journal, state["final_source_hashes"], state["final_protected_hashes"], binding["initial_protected_hashes"])
        elapsed = state["final_elapsed_seconds"]
        check(elapsed == finish["elapsed_at_finish_seconds"] == receipt.get("elapsed_seconds"), "Final task duration mismatch")
        check(state["finished_monotonic"] == finish["finished_monotonic"] and state["finished_at_utc"] == finish["finished_at_utc"] == receipt.get("utc_end"), "Finish timestamp mismatch")
        check(receipt.get("utc_start") == state["started_at_utc"], "Receipt start timestamp mismatch")
        check(receipt.get("task_binding") == binding, "Receipt task binding mismatch")
        check(receipt.get("operation_log") == journal, "Receipt/journal mismatch")
        check(receipt.get("operation_count") == operations and receipt.get("public_check_count") == public_budget, "Receipt budget counts mismatch")
        check(receipt.get("journal_sha256") == recorder.sha(journal_bytes), "Receipt journal digest mismatch")
        check(receipt.get("final_record_sha256") == previous, "Receipt final record digest mismatch")
        check(receipt.get("final_public_check_matches_source") == final_bound and receipt.get("last_executed_public_check_sequence") == last_public_sequence, "Receipt public binding summary mismatch")
        check(receipt.get("token_scope") == recorder.AUTHOR_SCOPE, "Receipt token scope mismatch")
        final_report = file_data(logdir / ("operation_%03d" % len(journal)) / "final_report.txt", "Missing full final report").decode("utf-8", errors="replace")
        check(receipt.get("final_report") == final_report, "Receipt final report mismatch")
        check(recorder.sha(final_report.encode()) == state["final_report_sha256"] == finish.get("final_report_sha256") == receipt.get("final_report_sha256"), "Final report hash mismatch")
        check(all(key in receipt and receipt[key] is None for key in recorder.NATIVE_FIELDS), "Native receipt usage populated or omitted")
        project_receipt = project / "_benchmark/work/receipt.json"
        check(file_data(project_receipt, "Missing project receipt") == file_data(receipt_path, "Missing log receipt"), "Project/log receipt mismatch")
    else:
        elapsed = max((r["elapsed_at_finish_seconds"] for r in journal), default=0)
    accepted = [r for r in journal if r["substantive"] and not r["rejected"]]
    rejections = collections.Counter(r["rejected"] for r in journal if r["rejected"])
    metrics = {
        "schema_version": recorder.SCHEMA_VERSION, "task_id": state["task_id"], "condition": state["condition"],
        "utc_start": state["started_at_utc"], "utc_end": state.get("finished_at_utc"),
        "frozen": finished, "elapsed_seconds": elapsed,
        "elapsed_seconds_scope": "Start through finish record" if finished else "Observed lower bound through last record; stage unfinished",
        "recorded_operation_seconds": sum(r["operation_wall_seconds"] for r in journal),
        "external_tool_seconds": sum(r.get("external_tool_wall_seconds") or 0 for r in journal),
        "external_tool_time_scope": "Caller-reported; already inside task clock when recorded promptly, never added again to elapsed_seconds",
        "substantive_operations": operations, "attempted_substantive_operations": sum(r["substantive"] for r in journal),
        "operation_kinds": dict(collections.Counter(r["kind"] for r in accepted)),
        "authored_output_tokens_o200k": sum(primary_by_kind.values()),
        "authored_output_tokens_by_kind": dict(sorted(primary_by_kind.items())),
        "returned_text_tokens_o200k": sum(returned_by_kind.values()),
        "returned_text_tokens_by_kind": dict(sorted(returned_by_kind.items())),
        "returned_text_scope": "Received/displayed tool text diagnostic, including recorder status; excluded from authored output",
        "public_check_attempts": len(requested_public), "public_check_budget_consumed": public_budget,
        "public_check_invocations": len(executed_public), "successful_public_checks": len(public_successes),
        "time_to_first_successful_public_check_seconds": public_successes[0]["elapsed_at_finish_seconds"] if public_successes else None,
        "first_successful_public_check_sequence": public_successes[0]["sequence"] if public_successes else None,
        "failed_public_checks": len(executed_public) - len(public_successes),
        "public_checker_nonzero_exits": sum(r["returncode"] != 0 for r in executed_public),
        "failed_operations": sum(r["returncode"] != 0 for r in journal),
        "subprocess_failures": sum(r["output_origin"] == "subprocess" and r["returncode"] != 0 for r in journal),
        "timeouts": sum(r["timed_out"] for r in journal), "validation_errors": sum(bool(r["validation_error"]) for r in journal),
        "rejected_operations": sum(rejections.values()), "rejection_reasons": dict(rejections),
        "truncated_responses": sum(r["returned_output_truncated"] for r in journal),
        "graphify_filter_errors": sum(bool((r.get("graphify_display_filter") or {}).get("error")) for r in journal),
        "final_public_check_matches_source": final_bound, "last_executed_public_check_sequence": last_public_sequence,
        "public_check_interpretation": "Limited public evidence only; does not imply completeness or private correctness",
        "budget_compliant": finished and operations <= limits["operations"] and elapsed <= limits["seconds"] and public_budget <= limits["public_checks"],
        "budget": limits, "elapsed_budget_overrun_seconds": max(0, elapsed - limits["seconds"]),
        "operation_budget_remaining": max(0, limits["operations"] - operations),
        "public_check_budget_remaining": max(0, limits["public_checks"] - public_budget),
        "recorder_audit_checks": checks, "recorder_audit_violations": violations,
        "verified_evidence_blobs": len(verified_blobs), "receipt_sha256": digest(receipt_path) if receipt_path.exists() else None,
        "journal_sha256": recorder.sha(journal_bytes), "recorder_sha256": binding["recorder_sha256"],
        "summarizer_sha256": digest(Path(__file__)), "final_report": final_report,
        "token_scope": recorder.AUTHOR_SCOPE, "encoding": recorder.ENCODING, "tiktoken_version": recorder.TIKTOKEN_VERSION,
        **{key: None for key in recorder.NATIVE_FIELDS},
    }
    if base_commit:
        # Descriptive only; no checker invocation and no correctness inference.
        raw = subprocess.check_output(["git", "diff", "--numstat", "--no-renames", base_commit], cwd=project, text=True)
        scope = set(state.get("final_source_hashes", binding["initial_source_hashes"]))
        original = set(subprocess.check_output(["git", "ls-tree", "-r", "--name-only", base_commit], cwd=project, text=True).splitlines())
        files, added, deleted = [], 0, 0
        for line in raw.splitlines():
            a, d, path = line.split("\t", 2)
            if path in scope or path in binding["initial_source_hashes"]:
                files.append(path)
                added += int(a) if a.isdigit() else 0
                deleted += int(d) if d.isdigit() else 0
        new = sorted(scope - original)
        for path in new:
            if path not in files:
                files.append(path)
                added += len((project / path).read_bytes().splitlines())
        metrics["patch_size"] = {"changed_files": len(set(files)), "paths": sorted(set(files)),
                                 "lines_added": added, "lines_deleted": deleted, "new_production_files": new,
                                 "interpretation": "Descriptive patch size, not correctness or maintainability"}
    return metrics


SUM_FIELDS = ("elapsed_seconds", "recorded_operation_seconds", "external_tool_seconds",
              "substantive_operations", "attempted_substantive_operations", "authored_output_tokens_o200k",
              "returned_text_tokens_o200k", "public_check_attempts", "public_check_budget_consumed",
              "public_check_invocations", "successful_public_checks", "failed_public_checks",
              "public_checker_nonzero_exits", "failed_operations", "subprocess_failures", "timeouts",
              "validation_errors", "rejected_operations", "truncated_responses", "graphify_filter_errors",
              "elapsed_budget_overrun_seconds")


def aggregate(rows):
    """Charge ALL supplied stage rows, including failed/rejected/unfinished ones.

    The caller selects stages, e.g. producer + fresh consumer for handoff costs.
    No filtering by correctness or public success occurs here; no native usage
    is inferred from text counts. Missing required stage metrics are an error.
    """
    rows = list(rows)
    out = {key: sum(row[key] for row in rows) for key in SUM_FIELDS}
    for field in ("authored_output_tokens_by_kind", "returned_text_tokens_by_kind", "rejection_reasons"):
        counts = collections.Counter()
        for row in rows:
            counts.update(row[field])
        out[field] = dict(sorted(counts.items()))
    first_successes = [row["time_to_first_successful_public_check_seconds"] for row in rows
                       if row["time_to_first_successful_public_check_seconds"] is not None]
    out.update(charged_stage_count=len(rows), scheduled_tasks=len(rows),
               charged_accounting_scope="Every supplied stage row, including failed and unfinished stages; no success filtering",
               median_stage_seconds=statistics.median(r["elapsed_seconds"] for r in rows) if rows else None,
               median_time_to_first_successful_public_check_seconds=statistics.median(first_successes) if first_successes else None,
               stages_with_successful_public_check=len(first_successes),
               final_public_bindings=sum(r["final_public_check_matches_source"] for r in rows),
               frozen_stages=sum(r["frozen"] for r in rows),
               budget_compliant_stages=sum(r["budget_compliant"] for r in rows),
               recorder_audit_checks=sum(r["recorder_audit_checks"] for r in rows),
               recorder_audit_violations=sum(len(r["recorder_audit_violations"]) for r in rows),
               token_scope=recorder.AUTHOR_SCOPE,
               public_check_interpretation="Public observations do not imply completeness or private correctness",
               **{key: None for key in recorder.NATIVE_FIELDS})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--log-dir", required=True, type=Path)
    parser.add_argument("--base-commit")
    parser.add_argument("--max-operations", type=int, default=40)
    parser.add_argument("--max-seconds", type=float, default=600)
    parser.add_argument("--max-public-checks", type=int, default=4)
    parser.add_argument("--return-chars", type=int, default=24000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = measure_task(args.project, args.log_dir, args.base_commit, args.max_operations,
                          args.max_seconds, args.max_public_checks, args.return_chars)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if result["recorder_audit_violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

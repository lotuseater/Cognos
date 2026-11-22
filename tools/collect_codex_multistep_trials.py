#!/usr/bin/env python3
"""Controller-only collection of 36 measured stages and 24 frozen outcomes.

No private checker is invoked until every planned final candidate and ancillary
stage is frozen, all 36 source/receipt snapshots have been saved, and a dated
all-candidate freeze receipt exists. Assessment uses copies, never solver trees.
Functional results, recorder/source integrity, budgets and treatment compliance
are separate. Every scheduled row remains in the denominator after audit failure.
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime
import json
import math
import os
from pathlib import Path
import shutil
import signal
import statistics
import subprocess
import sys
import time

import codex_multistep_tool as recorder
import prepare_codex_multistep_trials as preparation
import summarize_codex_multistep_metrics as measurement


REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests/fixtures/codex_multistep"
NATIVE_NULLS = {name: None for name in recorder.NATIVE_FIELDS}
FINAL_FAMILIES = {"navigation", "final"}
CLUSTER_LIMITATION = ("Four task/repetition pairs per contrast, from only two distinct scenarios. "
                      "Repetitions and requirement groups are clustered observations, not independent new task families; "
                      "no broad significance claim or confidence interval is inferred.")


class CollectionGateError(ValueError):
    """A complete, frozen scheduled denominator is not yet available."""


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def read(path):
    return recorder.parse_json(Path(path).read_bytes())


def sha(path):
    return recorder.sha(Path(path).read_bytes())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    recorder.write_json(path, value)


def timestamp(value):
    result = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Timestamp lacks timezone")
    return result


def expected_schedule():
    schedule = {}
    for replicate in (1, 2):
        for scenario in preparation.NAV_TASKS:
            for condition in preparation.NAV_CONDITIONS:
                sid = preparation.stage_id("navigation", scenario, replicate, condition)
                schedule[sid] = {"family": "navigation", "scenario": scenario,
                                 "replicate": replicate, "condition": condition, "parents": []}
        for scenario in preparation.HANDOFF_TASKS:
            draft = preparation.stage_id("draft", scenario, replicate, "draft")
            schedule[draft] = {"family": "draft", "scenario": scenario,
                               "replicate": replicate, "condition": "draft", "parents": []}
            for condition in preparation.FINAL_CONDITIONS:
                note = preparation.stage_id("note", scenario, replicate, "note_" + condition)
                final = preparation.stage_id("final", scenario, replicate, condition)
                schedule[note] = {"family": "note", "scenario": scenario, "replicate": replicate,
                                  "condition": "note_" + condition, "parents": [draft]}
                schedule[final] = {"family": "final", "scenario": scenario, "replicate": replicate,
                                   "condition": condition, "parents": [draft, note]}
    return schedule


def capture_plan(manifest):
    """Explicit instrumentation repairs select whole outcomes, never mixed costs."""
    planned = expected_schedule()
    schedule = {sid: dict(row) for sid, row in planned.items()}
    primary = {sid: sid for sid in schedule}
    slot_by_stage = {sid: sid for sid in schedule}
    replacements = manifest.get("capture_replacements", {})
    if not isinstance(replacements, dict):
        raise CollectionGateError("capture_replacements must be an explicit original-to-replacement map")
    targets = set()
    for original, declaration in replacements.items():
        if not isinstance(original, str) or not isinstance(declaration, dict):
            raise CollectionGateError("Invalid capture-replacement declaration")
        replacement = declaration.get("replacement_stage_id")
        if not isinstance(replacement, str) or replacement in planned or replacement in targets:
            raise CollectionGateError("Duplicate/invalid replacement stage identity")
        if declaration.get("instrumentation_only") is not True or declaration.get("private_results_unseen") is not True or not declaration.get("reason"):
            raise CollectionGateError("Replacement requires an explicit pre-private instrumentation-only declaration")
        targets.add(replacement)
    visited = set()
    for slot, base in planned.items():
        current, chain = slot, set()
        while current in replacements:
            if current in chain:
                raise CollectionGateError("Cyclic capture-replacement chain")
            chain.add(current)
            visited.add(current)
            replacement = replacements[current]["replacement_stage_id"]
            stage = manifest.get("stages", {}).get(replacement, {})
            replicate = stage.get("replicate")
            if not isinstance(replicate, int) or replicate <= 2:
                raise CollectionGateError("Replacement needs a distinct physical repetition identity")
            if replacement != preparation.stage_id(base["family"], base["scenario"], replicate, base["condition"]):
                raise CollectionGateError("Replacement stage name differs from its declared physical identity")
            schedule[replacement] = {**base, "replicate": replicate}
            slot_by_stage[replacement] = slot
            current = replacement
        primary[slot] = current
    if visited != set(replacements):
        raise CollectionGateError("Capture-replacement chain is orphaned or cyclic rather than rooted in a planned slot")
    active = set(primary.values())
    for sid, expected in schedule.items():
        parent_slots = planned[slot_by_stage[sid]]["parents"]
        if sid in active:
            # Future continuations must consume the actual replacement producers.
            expected["parents"] = [primary[parent] for parent in parent_slots]
        else:
            # Retained historical attempts keep their actual historical parents;
            # these must still belong to the same declared logical producer roles.
            historical = manifest.get("stages", {}).get(sid, {}).get("parents")
            if (not isinstance(historical, list)
                    or [slot_by_stage.get(parent) for parent in historical] != parent_slots):
                raise CollectionGateError("Superseded stage has an invalid historical parent lineage: " + sid)
            expected["parents"] = historical
    return schedule, primary, slot_by_stage


def require_all_frozen(manifest):
    """Read receipts only; never audit, import or execute candidate code here."""
    schedule, primary, slots = capture_plan(manifest)
    stages = manifest.get("stages", {})
    if (manifest.get("planned_final_outcomes") != 24 or manifest.get("planned_physical_stages") not in {36, len(schedule)}
            or manifest.get("replicates") != 2 or set(stages) != set(schedule)):
        missing, extra = sorted(set(schedule) - set(stages)), sorted(set(stages) - set(schedule))
        raise CollectionGateError(f"All {len(schedule)} planned/declared stages are required before collection; missing={missing}, extra={extra}")
    contexts, errors = {}, []
    primary_ids = set(primary.values())
    # Check the final denominator first, before ancillary audit/assessment.
    order = sorted(schedule, key=lambda sid: (schedule[sid]["family"] not in FINAL_FAMILIES, sid))
    for sid in order:
        stage, expected = stages[sid], schedule[sid]
        for key in ("family", "scenario", "condition", "replicate", "parents"):
            if stage.get(key) != expected[key]:
                errors.append(sid + ": scheduled identity/parents mismatch: " + key)
        try:
            project = Path(stage["project"])
            receipt = read(project / "_benchmark/work/receipt.json")
            if receipt.get("frozen") is not True or receipt.get("task_id") != sid or receipt.get("condition") != expected["condition"]:
                errors.append(sid + ": missing valid frozen stage receipt")
            contexts[sid] = {"stage": stage, "receipt": receipt, "config": read(stage["config"]),
                             "slot_id": slots[sid], "logical_replicate": expected_schedule()[slots[sid]]["replicate"],
                             "primary_stage": sid in primary_ids,
                             "primary_final_outcome": sid in primary_ids and expected["family"] in FINAL_FAMILIES}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(sid + ": " + str(exc))
    if errors:
        raise CollectionGateError("Private grading withheld: " + "; ".join(errors))
    if sum(c["primary_final_outcome"] for c in contexts.values()) != 24:
        raise CollectionGateError("The complete primary final denominator must be exactly 24")
    if (sum(c["primary_stage"] for c in contexts.values()) != 36
            or sum(c["primary_stage"] and c["stage"]["family"] == "draft" for c in contexts.values()) != 4
            or sum(c["primary_stage"] and c["stage"]["family"] == "note" for c in contexts.values()) != 8):
        raise CollectionGateError("Primary ancillary roles must contain exactly four drafts and eight notes")
    return contexts


def unknown_metrics(stage, receipt, errors):
    """Keep a corrupt stage in every denominator without inventing zero cost."""
    return {**{key: None for key in measurement.SUM_FIELDS}, **NATIVE_NULLS,
            "task_id": receipt.get("task_id"), "condition": stage["condition"],
            "frozen": receipt.get("frozen") is True, "budget_compliant": False,
            "authored_output_tokens_by_kind": {}, "returned_text_tokens_by_kind": {},
            "rejection_reasons": {}, "operation_kinds": {},
            "time_to_first_successful_public_check_seconds": None,
            "final_public_check_matches_source": False, "recorder_audit_checks": 0,
            "recorder_audit_violations": errors, "final_report": receipt.get("final_report"),
            "metric_values_available": False,
            "measurement_gap": "Recorder could not be audited; unavailable costs stay null and aggregates expose missing values",
            "token_scope": recorder.AUTHOR_SCOPE}


def aggregate_stage_rows(rows):
    """All rows count; any unknown additive value makes its total unknown."""
    rows = list(rows)
    safe = []
    missing = collections.defaultdict(list)
    for index, row in enumerate(rows):
        metric = row.get("metrics", row)
        clone = dict(metric)
        for key in measurement.SUM_FIELDS:
            value = metric.get(key)
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                missing[key].append(row.get("stage_id", metric.get("task_id", str(index))))
                clone[key] = 0
        safe.append(clone)
    result = measurement.aggregate(safe)
    result["known_metric_subtotals"] = {key: result[key] for key in missing}
    result["missing_metric_stage_ids"] = dict(missing)
    for key in missing:
        result[key] = None
    if missing.get("elapsed_seconds"):
        result["median_stage_seconds"] = None
    result["all_metric_values_available"] = not missing
    return result


def option(command, name):
    indices = [i for i, value in enumerate(command) if value == name]
    if len(indices) != 1 or indices[0] + 1 >= len(command):
        raise ValueError("Expected one command option " + name)
    return command[indices[0] + 1]


def confined_file(project, cwd, value):
    path = (Path(cwd) / value).resolve()
    if not path.is_relative_to(project):
        raise ValueError("Evidence path outside assigned project")
    return path


def tool_evidence(context):
    stage, cfg, receipt = context["stage"], context["config"], context["receipt"]
    project, logdir = Path(stage["project"]).resolve(), Path(stage["log_dir"])
    graphify, serena, violations = [], [], []
    for row in receipt.get("operation_log", []):
        folder = logdir / ("operation_%03d" % row["sequence"])
        try:
            request = read(folder / "request.json")
        except (OSError, ValueError) as exc:
            violations.append(f"Cannot inspect tool request {row['sequence']}: {exc}")
            continue
        if "external_response" in request:
            response, args = request["external_response"], request.get("arguments", {})
            entry = {"sequence": row["sequence"], "tool_name": request.get("tool_name"),
                     "request_sha256": row.get("request_sha256"),
                     "response_sha256": row.get("artifacts", {}).get("external_response.json", {}).get("sha256"),
                     "returncode": row.get("returncode"), "filter": row.get("graphify_display_filter"),
                     "external_seconds": row.get("external_tool_wall_seconds"), "arguments": args,
                     "valid_bound_query": False}
            configured = cfg.get("graphify")
            if not configured or request.get("tool_name") != configured["tool"]:
                violations.append(f"Unexpected external tool at operation {row['sequence']}")
            else:
                structured = response.get("structuredContent", {}) if isinstance(response, dict) else {}
                entry.update(repository_id=structured.get("repositoryId"), commit_sha=structured.get("commitSha"),
                             provider_tool=structured.get("tool"))
                bound = (structured.get("repositoryId") == configured["repository_id"]
                         and structured.get("commitSha") == configured["expected_commit"]
                         and structured.get("tool") == "query_graph")
                entry["valid_bound_query"] = bool(bound and row.get("returncode") == 0
                    and row.get("output_origin") == "external_response" and row.get("graphify_display_filter") is not None
                    and not row["graphify_display_filter"].get("error"))
                if not isinstance(args, dict):
                    violations.append(f"Unparseable Graphify arguments at {row['sequence']}")
                else:
                    if args.get("repository_id") != configured["repository_id"]:
                        violations.append(f"Graphify requested another repository at {row['sequence']}")
                    for key, maximum in (("budget", configured["max_budget"]), ("k", configured["max_k"])):
                        value = args.get(key)
                        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= maximum):
                            violations.append(f"Graphify {key} exceeds declared scope at {row['sequence']}")
            graphify.append(entry)
        command = request.get("command")
        if not isinstance(command, list) or not any(isinstance(x, str) and Path(x).name == "serena_context_probe.py" for x in command):
            continue
        entry = {"sequence": row["sequence"], "command": command, "request_sha256": row.get("request_sha256"),
                 "returncode": row.get("returncode"), "subprocess_executed": row.get("subprocess_executed"),
                 "calls": [], "verified": False, "errors": []}
        configured = cfg.get("serena")
        try:
            if configured is None or configured["adapter"] not in command:
                raise ValueError("Unexpected Serena adapter invocation")
            cwd = Path(row.get("cwd", project))
            if confined_file(project, cwd, option(command, "--project")) != project:
                raise ValueError("Serena project does not match the assigned source")
            if confined_file(project, cwd, option(command, "--state-dir")) != Path(configured["isolated_state"]).resolve():
                raise ValueError("Serena state is not the declared isolated state")
            output = confined_file(project, cwd, option(command, "--output"))
            requests = confined_file(project, cwd, option(command, "--requests"))
            frozen_work = receipt.get("final_work_artifact_hashes", {})
            for path in (output, requests):
                if frozen_work.get(path.relative_to(project).as_posix()) != sha(path):
                    raise ValueError("Serena input/output is not bound to the final work-artifact receipt")
            report, requested = read(output), read(requests)
            if report.get("backend") != "actual_serena_python_api_lsp" or report.get("project") != str(project) or report.get("inference_calls") != 0:
                raise ValueError("Serena adapter provenance mismatch")
            if not isinstance(requested, list) or not isinstance(report.get("calls"), list):
                raise ValueError("Invalid Serena request/call list")
            for index, call in enumerate(report["calls"]):
                if index >= len(requested) or call.get("tool") != requested[index].get("tool") or call.get("arguments") != requested[index].get("arguments"):
                    raise ValueError("Serena executed calls differ from saved requests")
                if call.get("tool") not in configured["allowed_tools"]:
                    raise ValueError("Serena used an undeclared tool")
                entry["calls"].append({"tool": call["tool"], "arguments": call.get("arguments"),
                    "ok": call.get("ok") is True and isinstance(call.get("raw"), str),
                    "elapsed_seconds": call.get("elapsed_seconds"), "error": call.get("error")})
            entry.update(verified=bool(row.get("subprocess_executed")), report_path=str(output), report_sha256=sha(output),
                         requests_path=str(requests), requests_sha256=sha(requests),
                         serena_version=report.get("serena_version"), serena_source_commit=report.get("serena_source_commit"),
                         backend=report.get("backend"), languages=report.get("languages"),
                         initialization_error=report.get("initialization_error"), adapter_elapsed_seconds=report.get("elapsed_seconds"))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            entry["errors"].append(str(exc))
            violations.append(f"Serena evidence operation {row['sequence']}: {exc}")
        serena.append(entry)
    graphify_valid = sum(row["valid_bound_query"] for row in graphify)
    serena_calls = sum(len(row["calls"]) for row in serena if row["verified"])
    serena_success = sum(call["ok"] for row in serena if row["verified"] for call in row["calls"])
    required = stage["condition"] if stage["condition"] in {"graphify", "serena"} else None
    met = graphify_valid > 0 if required == "graphify" else serena_success > 0 if required == "serena" else True
    return {"required_tool": required, "required_tool_met": met, "policy_violations": violations,
            "tool_policy_compliant": met and not violations,
            "recorded_graphify_attempts": len(graphify), "valid_bound_graphify_queries": graphify_valid,
            "recorded_serena_adapter_attempts": len(serena), "verified_serena_calls": serena_calls,
            "successful_serena_calls": serena_success, "graphify_evidence": graphify, "serena_evidence": serena,
            "provenance_scope": "Actual tool-result/adapter evidence recorded by the study protocol; not native provider usage telemetry"}


def note_compliance(context):
    receipt, stage = context["receipt"], context["stage"]
    accepted = [row for row in receipt.get("operation_log", []) if row.get("substantive") and not row.get("rejected")]
    reads = sum(row["kind"] in {"read", "search", "diagnostic"} for row in accepted)
    writes = sum(row["kind"] == "edit" for row in accepted)
    other = [row["sequence"] for row in accepted if row["kind"] not in {"read", "search", "diagnostic", "edit", "note"}]
    note = Path(stage["project"]) / "_benchmark/work/handoff.txt"
    try:
        text = note.read_text(encoding="utf-8")
        note_hash, chars, exists = sha(note), len(text), True
    except (OSError, UnicodeError):
        note_hash, chars, exists = None, None, False
    bound = exists and receipt.get("final_work_artifact_hashes", {}).get("_benchmark/work/handoff.txt") == note_hash
    return {"note_exists": exists, "note_sha256": note_hash, "note_characters": chars,
            "note_length_compliant": exists and chars <= 1800,
            "read_search_diagnostic_operations": reads, "edit_write_operations": writes,
            "narrative_note_operations": sum(row["kind"] == "note" for row in accepted),
            "other_executable_operation_sequences": other,
            "read_write_cap_compliant": reads <= 3 and writes <= 1 and not other,
            "note_frozen_hash_matches": bound,
            "note_protocol_compliant": bool(bound and chars <= 1800 and reads <= 3 and writes <= 1 and not other),
            "scope": "Accepted failed attempts consume the caps; rejected requests remain charged in authored metrics. Narrative notes consume the general four-operation budget."}


def audit_stage(sid, context, frozen_at):
    stage, cfg, receipt = context["stage"], context["config"], context["receipt"]
    errors, anchor_errors, membership_errors = [], [], []
    if sha(stage["config"]) != stage.get("config_sha256"):
        errors.append("Prepared configuration hash changed")
    for key in ("family", "scenario", "condition", "replicate"):
        if cfg.get(key) != stage[key]:
            errors.append("Configuration identity mismatch: " + key)
    if cfg.get("stage_id") != sid or cfg.get("task_id") != sid or cfg.get("parent_stage_ids") != stage["parents"]:
        errors.append("Configuration stage or parent identity mismatch")
    try:
        if timestamp(frozen_at) > timestamp(receipt["utc_start"]) or timestamp(receipt["utc_start"]) > timestamp(receipt["utc_end"]):
            errors.append("Stage timestamps violate the pre-inference freeze ordering")
    except (ValueError, TypeError, KeyError) as exc:
        errors.append("Invalid stage timestamp: " + str(exc))
    for function, destination in ((preparation.verify_preparation_anchor, anchor_errors), (preparation.verify_project_membership, membership_errors)):
        try:
            function(stage, receipt) if function is preparation.verify_preparation_anchor else function(stage)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
            destination.append(str(exc))
    kwargs = {key: cfg[key] for key in ("max_operations", "max_seconds", "max_public_checks", "return_chars")}
    try:
        measured = measurement.measure_task(Path(stage["project"]), Path(stage["log_dir"]), stage["initial_git_commit"], **kwargs)
        measured["metric_values_available"] = True
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as first:
        # A Git descriptive-diff error must not erase otherwise valid costs.
        try:
            measured = measurement.measure_task(Path(stage["project"]), Path(stage["log_dir"]), **kwargs)
            measured["recorder_audit_violations"].append("Initial Git/patch audit failed: " + str(first))
            measured["metric_values_available"] = True
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as second:
            measured = unknown_metrics(stage, receipt, [str(first), str(second)])
    tools = tool_evidence(context)
    local_errors = errors + anchor_errors + membership_errors + measured["recorder_audit_violations"]
    row = {"stage_id": sid, **{key: stage[key] for key in ("family", "scenario", "condition", "replicate")},
           "primary_slot_id": context["slot_id"], "logical_replicate": context["logical_replicate"],
           "primary_stage": context["primary_stage"],
           "primary_final_outcome": context["primary_final_outcome"], "capture_complete": True,
           "parent_stage_ids": stage["parents"], "project": stage["project"], "log_dir": stage["log_dir"],
           "config_path": stage["config"], "config_sha256": sha(stage["config"]),
           "initial_git_commit": stage["initial_git_commit"], "receipt_sha256": sha(Path(stage["project"]) / "_benchmark/work/receipt.json"),
           "metrics": measured, "tool_use": tools, "configuration_violations": errors,
           "preparation_anchor_violations": anchor_errors, "project_membership_violations": membership_errors,
           "attachment_violations": [], "integrity_violations": local_errors,
           "recorder_audit_pass": not measured["recorder_audit_violations"], "preparation_anchor_pass": not anchor_errors,
           "project_membership_pass": not membership_errors, "local_integrity_pass": not local_errors,
           "budget_compliant": measured["budget_compliant"], "treatment_compliant": tools["tool_policy_compliant"],
           "producer_identity": {"stage_id": sid, "receipt_task_id": receipt["task_id"], "condition": receipt["condition"],
                                 "agent_id": stage.get("agent_id"), "model_override": cfg.get("model_override")},
           **NATIVE_NULLS}
    if stage["family"] == "note":
        row["note"] = note_compliance(context)
        row["treatment_compliant"] &= row["note"]["note_protocol_compliant"]
    return row


def audit_attachments(manifest, contexts, rows):
    records = []
    by_downstream = collections.defaultdict(list)
    for attachment in manifest.get("attachments", []):
        by_downstream[attachment.get("downstream")].append(attachment)
    unexpected = sorted(set(by_downstream) - {sid for sid, c in contexts.items() if c["stage"]["family"] in {"note", "final"}})
    if unexpected:
        raise CollectionGateError("Unexpected attachment destinations: " + str(unexpected))
    for sid, context in contexts.items():
        stage, receipt = context["stage"], context["receipt"]
        if stage["family"] not in {"note", "final"}:
            continue
        issues, checks = [], 0

        def check(value, message):
            nonlocal checks
            checks += 1
            if not value:
                issues.append(message)

        links = by_downstream.get(sid, [])
        check(len(links) == 1, "Exactly one declared attachment is required")
        if len(links) != 1:
            rows[sid]["attachment_violations"].extend(issues)
            records.append({"downstream": sid, "checks": checks, "violations": issues})
            continue
        attached = links[0]
        draft_id = stage["parents"][0]
        draft = contexts[draft_id]
        check(draft["stage"]["family"] == "draft", "First actual parent is not a draft producer")
        draft_receipt, draft_stage = draft["receipt"], draft["stage"]
        check(attached.get("upstream") == draft_id, "Wrong draft producer")
        check(attached.get("upstream_receipt_sha256") == rows[draft_id]["receipt_sha256"], "Attached draft receipt changed")
        check(attached.get("source_hashes") == draft_receipt["final_source_hashes"], "Attachment source map differs from actual draft")
        for rel, value in draft_receipt["final_source_hashes"].items():
            check(stage["initial_file_hashes"].get(rel) == value, "Draft source attachment mismatch: " + rel)
        expected_sources = draft_receipt["final_source_hashes"] if stage["family"] == "final" else {}
        check(receipt["task_binding"]["initial_source_hashes"] == expected_sources, "Downstream initial production scope differs from actual draft")
        for rel, value in draft_stage["initial_file_hashes"].items():
            if rel.startswith("public/") or (rel.startswith("project/") and rel not in draft_receipt["task_binding"]["source_paths"]):
                # Source siblings may be editable through explicit helper scope;
                # immutable documentation and public history must be identical.
                if rel in draft_receipt["final_source_hashes"]:
                    continue
                check(stage["initial_file_hashes"].get(rel) == value, "Past public history/documentation mismatch: " + rel)
        project = Path(stage["project"])
        try:
            previous = read(project / "_benchmark/PREVIOUS_STAGE.json")
            expected_checks = [{"sequence": row["sequence"], "command": row.get("command"), "result": row.get("public_result"),
                                "source_hashes": row.get("source_hashes_at_public_check")}
                               for row in draft_receipt["operation_log"] if row.get("controlling_public_check")]
            check(previous == {"upstream_stage": draft_id, "source_hashes": draft_receipt["final_source_hashes"],
                  "receipt_sha256": rows[draft_id]["receipt_sha256"], "final_report": draft_receipt["final_report"],
                  "public_checks": expected_checks}, "Previous-stage evidence differs from actual frozen draft")
            expected_trace = []
            for row in draft_receipt["operation_log"]:
                folder = Path(draft_stage["log_dir"]) / ("operation_%03d" % row["sequence"])
                expected_trace.append({"sequence": row["sequence"], "request": read(folder / "request.json"),
                                       "returned_text": (folder / "returned_text.txt").read_text(encoding="utf-8")})
            check(read(project / "_benchmark/stage1_trace.json") == expected_trace, "Past executed trace differs from actual draft records")
            patch = subprocess.check_output(["git", "diff", "--no-ext-diff", draft_stage["initial_git_commit"], "--", "project"], cwd=draft_stage["project"])
            check((project / "_benchmark/previous_stage.patch").read_bytes() == patch, "Attached descriptive patch differs from frozen draft")
            attached_at = timestamp(attached["attached_at_utc"])
            check(timestamp(draft_receipt["utc_end"]) <= attached_at <= timestamp(receipt["utc_start"]), "Attachment is not between draft freeze and downstream start")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            check(False, "Attachment evidence inspection failed: " + str(exc))
        if stage["family"] == "note":
            check(attached.get("kind") == "draft_to_note", "Wrong note attachment kind")
            for rel, value in draft_receipt["final_source_hashes"].items():
                check(receipt["task_binding"]["initial_protected_hashes"].get(rel) == value, "Note producer did not protect actual draft source: " + rel)
        else:
            check(attached.get("kind") == "draft_note_to_final", "Wrong continuation attachment kind")
            note_id = stage["parents"][1]
            note, note_row = contexts[note_id], rows[note_id]
            check(note["stage"]["family"] == "note", "Second actual parent is not a note producer")
            check(note["stage"]["parents"] == [draft_id], "Actual note producer used a different draft parent")
            check(attached.get("note_stage") == note_id, "Wrong note producer")
            check(attached.get("note_receipt_sha256") == note_row["receipt_sha256"], "Attached note receipt changed")
            try:
                note_path = Path(note["stage"]["project"]) / "_benchmark/work/handoff.txt"
                if attached.get("note_available", True) is False:
                    note_hash, note_chars = recorder.sha(b""), 0
                    check(not note_path.exists() and "_benchmark/work/handoff.txt" not in note["receipt"]["final_work_artifact_hashes"],
                          "Declared missing-note fallback has an actual or frozen producer note")
                    check((project / "_benchmark/handoff.txt").read_bytes() == b"", "Missing-note fallback must deliver exact empty bytes")
                    check(sha(attached["fallback_addendum_path"]) == attached["fallback_addendum_sha256"],
                          "Missing-note operational fallback addendum changed")
                else:
                    check(attached.get("note_available", True) is True, "Invalid note-availability declaration")
                    note_hash, note_chars = sha(note_path), len(note_path.read_text(encoding="utf-8"))
                    check(note["receipt"]["final_work_artifact_hashes"].get("_benchmark/work/handoff.txt") == note_hash,
                          "Note differs from its frozen output artifact")
                check(attached.get("note_sha256") == note_hash == sha(project / "_benchmark/handoff.txt")
                      == stage["initial_file_hashes"].get("_benchmark/handoff.txt"), "Handoff attachment hash mismatch")
                check(attached.get("note_characters") == note_chars and attached.get("note_within_limit") == (note_chars <= 1800), "Attachment note-length metadata mismatch")
                check(timestamp(note["receipt"]["utc_end"]) <= timestamp(attached["attached_at_utc"]) <= timestamp(receipt["utc_start"]), "Continuation attachment precedes note freeze or follows solver start")
                for name in ("PREVIOUS_STAGE.json", "previous_stage.patch", "stage1_trace.json"):
                    rel = "_benchmark/" + name
                    check(stage["initial_file_hashes"].get(rel) == note["stage"]["initial_file_hashes"].get(rel), "Final/note history differs: " + rel)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                check(False, "Note attachment inspection failed: " + str(exc))
        rows[sid]["attachment_violations"].extend(issues)
        records.append({"downstream": sid, "attachment": attached, "checks": checks, "violations": issues})
    return records


def audit_capture_replacements(manifest, contexts, rows):
    results, incoming, outgoing = [], {}, {}
    for original, declaration in manifest.get("capture_replacements", {}).items():
        replacement = declaration["replacement_stage_id"]
        before, after = contexts[original], contexts[replacement]
        errors = []
        try:
            if sha(declaration["addendum_path"]) != declaration["addendum_sha256"]:
                errors.append("Instrumentation-repair addendum hash mismatch")
            if (declaration.get("original_receipt_sha256") is not None
                    and declaration["original_receipt_sha256"] != rows[original]["receipt_sha256"]):
                errors.append("Replacement declaration original receipt hash mismatch")
            earlier = {p: h for p, h in before["stage"]["initial_file_hashes"].items() if p != "_benchmark/TASK_METADATA.json"}
            later = {p: h for p, h in after["stage"]["initial_file_hashes"].items() if p != "_benchmark/TASK_METADATA.json"}
            if earlier != later:
                errors.append("Replacement did not start from byte-identical original initial public files")
            metadata = []
            for context in (before, after):
                digest = context["receipt"]["task_binding"]["initial_protected_hashes"]["_benchmark/TASK_METADATA.json"]
                value = read(Path(context["stage"]["log_dir"]) / "blobs" / digest)
                for key in ("task_id", "replicate", "capture_repeat_of", "repeat_of"):
                    value.pop(key, None)
                metadata.append(value)
            if metadata[0] != metadata[1]:
                errors.append("Replacement task metadata changed beyond new stage identity")
            if not timestamp(before["receipt"]["utc_end"]) <= timestamp(declaration["declared_at_utc"]) <= timestamp(after["receipt"]["utc_start"]):
                errors.append("Replacement declaration was not between original finish and fresh replacement start")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append("Cannot audit capture replacement: " + str(exc))
        rows[original]["capture_complete"] = False
        incoming[replacement] = {"original_stage_id": original, "declaration": declaration}
        outgoing[original] = {"replacement_stage_id": replacement, "declaration": declaration}
        rows[replacement]["integrity_violations"].extend(errors)
        results.append({"original_stage_id": original, "replacement_stage_id": replacement,
                        "declaration": declaration, "violations": errors})
    for sid in set(incoming) | set(outgoing):
        rows[sid]["capture_disposition"] = {
            "role": "whole_outcome_primary_replacement" if rows[sid]["primary_stage"] else "supplementary_compromised_capture",
            "incoming_replacement": incoming.get(sid), "outgoing_replacement": outgoing.get(sid)}
    return results


def snapshot_stage(sid, context, row, output):
    project = Path(context["stage"]["project"]).resolve()
    directory = output / "stages" / sid
    tree = directory / "candidate"
    tree.mkdir(parents=True)
    hashes, errors = {}, []
    for source in preparation.public_files(project):
        rel = source.relative_to(project).as_posix()
        if rel.startswith(".serena/cache/") or rel.startswith(".serena/memories/"):
            continue
        try:
            # Do not dereference a changed directory symlink outside the project.
            if not source.resolve().is_relative_to(project):
                raise ValueError("Snapshot path escapes assigned project")
            data = source.read_bytes()
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            hashes[rel] = recorder.sha(data)
        except (OSError, ValueError) as exc:
            errors.append(rel + ": " + str(exc))
    shutil.copyfile(project / "_benchmark/work/receipt.json", directory / "solver_receipt.json")
    shutil.copyfile(context["stage"]["config"], directory / "config.json")
    row["snapshot"] = {"directory": str(directory), "candidate_path": str(tree),
                       "file_hashes": hashes, "source_hashes": {}, "errors": errors,
                       "receipt_sha256": sha(directory / "solver_receipt.json"), "captured_at_utc": now()}
    binding = context["receipt"]["task_binding"]
    try:
        row["snapshot"]["source_hashes"] = recorder.source_hashes(tree, binding["source_paths"], binding["source_helper_dirs"])
    except (OSError, ValueError) as exc:
        errors.append("Snapshot source binding: " + str(exc))
    row["integrity_violations"].extend("Snapshot: " + error for error in errors)
    write(directory / "snapshot.json", row["snapshot"])


def requirement_groups(family, scenario, stage_number=2):
    area = "navigation" if family == "navigation" else "handoff"
    case = read(FIXTURE / area / scenario / "manifest.json")
    if area == "navigation":
        groups = [{**row, "key": row["id"]} for row in case["requirement_groups"]]
        expected = case["groups_total"]
    else:
        groups = [{**row, "key": row["name"]} for row in case["groups"] if row["introduced_stage"] <= stage_number]
        expected = case["stage1_groups" if stage_number == 1 else "stage2_groups"]
    if len(groups) != expected or len({group["key"] for group in groups}) != len(groups):
        raise ValueError("Invalid frozen requirement-group manifest: " + scenario)
    return groups


def normalize_assessment(raw, expected, returncode, timed_out):
    issues, actual = [], {}
    if not isinstance(raw, dict) or not isinstance(raw.get("groups"), list):
        issues.append("Checker did not return one complete structured JSON report")
        raw = {}
    for group in raw.get("groups", []):
        if not isinstance(group, dict):
            issues.append("Invalid reported group")
            continue
        key = group.get("id", group.get("name"))
        if not isinstance(key, str) or key in actual or not isinstance(group.get("passed"), bool):
            issues.append("Duplicate/invalid group identity or status")
            continue
        actual[key] = group
    expected_keys = {group["key"] for group in expected}
    if set(actual) != expected_keys:
        issues.append("Reported group membership differs from the frozen requirement denominator")
    groups = []
    for definition in expected:
        observed = actual.get(definition["key"])
        groups.append({"key": definition["key"], "name": definition["name"],
                       "passed": bool(observed and observed["passed"]), "observed": observed is not None,
                       "error": observed.get("error") if observed else "Group not reported",
                       "kind": observed.get("kind") if observed else "not_reported", "definition": definition})
    passed = sum(group["passed"] for group in groups)
    if raw and (raw.get("groups_passed") != passed or raw.get("groups_total") != len(expected)
                or raw.get("fully_passing") is not (passed == len(expected))):
        issues.append("Checker aggregate fields do not match named groups")
    return {"groups": groups, "groups_passed": passed, "groups_total": len(expected),
            "groups_observed": sum(group["observed"] for group in groups), "schema_violations": issues,
            "functional_pass": not issues and passed == len(expected) and returncode == 0 and not timed_out,
            "failed_group_keys": [group["key"] for group in groups if not group["passed"]]}


def run_private_grade(row, context, output, freeze_receipt, timeout=90):
    if row["family"] == "note":
        raise CollectionGateError("Note stages are audited for compliance and cost, never privately graded")
    proof = read(freeze_receipt)
    if (proof.get("scheduled_final_outcomes") != 24 or len(proof.get("primary_final_stage_ids", [])) != 24
            or len(proof.get("primary_draft_stage_ids", [])) != 4 or len(proof.get("primary_note_stage_ids", [])) != 8
            or len(proof.get("final_stage_ids", [])) != proof.get("physical_final_candidate_count")
            or proof.get("physical_stage_count") != (proof.get("physical_final_candidate_count", -100)
                + proof.get("physical_draft_stage_count", -100) + proof.get("physical_note_stage_count", -100))
            or proof.get("physical_stage_count") != len(proof.get("stages", []))
            or not set(proof["primary_final_stage_ids"]).issubset(proof["final_stage_ids"])):
        raise CollectionGateError("Private checker requires the complete persisted all-candidate freeze receipt")
    sid, family, scenario = row["stage_id"], row["family"], row["scenario"]
    stage_number = 1 if family == "draft" else 2
    expected = requirement_groups(family, scenario, stage_number)
    copy_root = output / "grading_work" / sid
    shutil.copytree(row["snapshot"]["candidate_path"], copy_root)
    directory = output / "stages" / sid
    checker = FIXTURE / ("navigation" if family == "navigation" else "handoff") / scenario / "private" / ("check.py" if family == "navigation" else "checks.py")
    command = [sys.executable, str(checker), "--project", str(copy_root)]
    if family != "navigation":
        command += ["--stage", str(stage_number)]
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    started, started_utc = time.monotonic(), now()
    stdout, stderr, returncode, timed_out = b"", b"", None, False
    try:
        proc = subprocess.Popen(command, cwd=copy_root, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = proc.communicate()
            timed_out = True
        returncode = proc.returncode
    except (OSError, ValueError) as exc:
        stderr = str(exc).encode()
    (directory / "grading.stdout.bytes").write_bytes(stdout)
    (directory / "grading.stderr.bytes").write_bytes(stderr)
    (directory / "grading.stdout.txt").write_text(stdout.decode("utf-8", errors="replace"), encoding="utf-8")
    (directory / "grading.stderr.txt").write_text(stderr.decode("utf-8", errors="replace"), encoding="utf-8")
    try:
        raw = recorder.parse_json(stdout)
    except (ValueError, UnicodeError):
        raw = None
    assessment = normalize_assessment(raw, expected, returncode, timed_out)
    binding = context["receipt"]["task_binding"]
    try:
        copied_sources = recorder.source_hashes(copy_root, binding["source_paths"], binding["source_helper_dirs"])
        source_unchanged = copied_sources == row["snapshot"]["source_hashes"]
        copied_protected = recorder.protected_hashes(copy_root, binding["protected_public_paths"])
        original_snapshot_protected = recorder.protected_hashes(Path(row["snapshot"]["candidate_path"]), binding["protected_public_paths"])
        protected_unchanged = copied_protected == original_snapshot_protected
    except (OSError, ValueError):
        source_unchanged = protected_unchanged = False
    result = {"command": command, "checker_sha256": sha(checker), "stage_number": stage_number,
              "started_at_utc": started_utc, "finished_at_utc": now(), "elapsed_seconds": time.monotonic() - started,
              "returncode": returncode, "timed_out": timed_out, "stdout_sha256": recorder.sha(stdout),
              "stderr_sha256": recorder.sha(stderr), "raw_assessment": raw, "assessment": assessment,
              "grading_copy_source_unchanged": source_unchanged, "grading_copy_protected_inputs_unchanged": protected_unchanged,
              "all_candidates_frozen_receipt_sha256": sha(freeze_receipt),
              "cost_scope": "Controller evaluation, excluded from solver output and task-time totals"}
    write(directory / "private_assessment.json", result)
    return result


def preservation(final_row, draft_row):
    final_groups = {row["key"]: row for row in final_row["assessment"]["groups"]}
    draft_groups = {row["key"]: row for row in draft_row["assessment"]["groups"]}
    achieved = {key for key, row in draft_groups.items() if row["passed"]}
    retained = sorted(key for key in achieved if final_groups.get(key, {}).get("passed"))
    regressed = sorted(achieved - set(retained))
    newly_fixed = sorted(key for key in set(draft_groups) - achieved if final_groups.get(key, {}).get("passed"))
    return {"draft_stage_id": draft_row["stage_id"], "stage1_requirement_groups_total": len(draft_groups),
            "actual_draft_groups_achieved": sorted(achieved), "actual_draft_groups_achieved_count": len(achieved),
            "achieved_draft_groups_retained": retained, "achieved_draft_groups_retained_count": len(retained),
            "regressed_achieved_draft_groups": regressed, "stage1_groups_newly_fixed": newly_fixed,
            "stage1_final_groups_passed": sum(bool(final_groups.get(key, {}).get("passed")) for key in draft_groups),
            "stage1_groups_still_failing": sorted(key for key in draft_groups if not final_groups.get(key, {}).get("passed")),
            "new_stage2_groups_passed": sum(row["passed"] for key, row in final_groups.items() if key not in draft_groups),
            "new_stage2_groups_total": len(set(final_groups) - set(draft_groups)),
            "draft_integrity_pass": draft_row["integrity_pass"],
            "scope": "Achieved means measured on the actual shared draft after all finals froze; all stage-one requirements remain part of final correctness"}


def charge_pipeline(final_row, rows):
    ids = [*final_row["parent_stage_ids"], final_row["stage_id"]]
    if final_row["family"] == "final" and [rows[sid]["family"] for sid in ids] != ["draft", "note", "final"]:
        raise ValueError("A handoff pipeline must charge its actual draft, policy note and continuation exactly once")
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate physical stage inside one policy pipeline")
    charged = aggregate_stage_rows([rows[sid] for sid in ids])
    charged.update(charged_stage_ids=ids, shared_draft_stage_id=ids[0] if final_row["family"] == "final" else None,
                   accounting_scope="Shared draft charged once to each policy; physical study totals count its stage once",
                   pipeline_integrity_pass=all(rows[sid]["integrity_pass"] for sid in ids),
                   pipeline_budget_compliant=all(rows[sid]["budget_compliant"] for sid in ids),
                   pipeline_treatment_compliant=all(rows[sid]["treatment_compliant"] for sid in ids))
    return charged


def distribution(values):
    values = list(values)
    known = [value for value in values if isinstance(value, (int, float)) and math.isfinite(value)]
    return {"n": len(values), "observed": len(known), "missing": len(values)-len(known),
            "median": statistics.median(known) if known else None,
            "min": min(known) if known else None, "max": max(known) if known else None}


def difference(a, b):
    return a - b if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None


def paired_contrasts(final_rows):
    index = {(r["family"], r["scenario"], r.get("logical_replicate", r["replicate"]), r["condition"]): r for r in final_rows}
    contrasts = []
    for family, baseline, treatments, scenarios in (
            ("navigation", "ordinary", ("graphify", "serena", "evidence"), preparation.NAV_TASKS),
            ("final", "generic", ("structured",), preparation.HANDOFF_TASKS)):
        for treatment in treatments:
            pairs = []
            for scenario in scenarios:
                for replicate in (1, 2):
                    base, treated = index[(family, scenario, replicate, baseline)], index[(family, scenario, replicate, treatment)]
                    bm = base["metrics"] if family == "navigation" else base["charged_pipeline_metrics"]
                    tm = treated["metrics"] if family == "navigation" else treated["charged_pipeline_metrics"]
                    pairs.append({"scenario": scenario, "replicate": replicate,
                        "baseline_stage_id": base["stage_id"], "treatment_stage_id": treated["stage_id"],
                        "authored_output_token_delta": difference(tm["authored_output_tokens_o200k"], bm["authored_output_tokens_o200k"]),
                        "elapsed_seconds_delta": difference(tm["elapsed_seconds"], bm["elapsed_seconds"]),
                        "groups_passed_delta": treated["assessment"]["groups_passed"]-base["assessment"]["groups_passed"],
                        "groups_total_per_run": base["assessment"]["groups_total"],
                        "functional_success_delta": int(treated["functional_pass"])-int(base["functional_pass"]),
                        "valid_success_delta": int(treated["valid_functional_pass"])-int(base["valid_functional_pass"]),
                        "final_stage_authored_output_token_delta": difference(treated["metrics"]["authored_output_tokens_o200k"], base["metrics"]["authored_output_tokens_o200k"]),
                        "final_stage_elapsed_seconds_delta": difference(treated["metrics"]["elapsed_seconds"], base["metrics"]["elapsed_seconds"]),
                        "achieved_draft_groups_retained_delta": (treated["preservation"]["achieved_draft_groups_retained_count"]-base["preservation"]["achieved_draft_groups_retained_count"]) if family == "final" else None})
            keys = ("authored_output_token_delta", "elapsed_seconds_delta", "groups_passed_delta", "functional_success_delta", "valid_success_delta")
            contrasts.append({"family": family, "baseline": baseline, "treatment": treatment,
                "cost_scope": "Final navigation stage" if family == "navigation" else "Full charged draft + policy note + continuation pipeline",
                "sign_convention": "Treatment minus baseline; negative output/time is lower for treatment, positive groups is higher coverage",
                "pairs": pairs, "paired_delta_distributions": {key: distribution(pair[key] for pair in pairs) for key in keys},
                "distinct_scenarios": len(scenarios), "paired_runs": len(pairs), "cluster_limitation": CLUSTER_LIMITATION})
    return contrasts


def quality_totals(rows):
    rows = list(rows)
    return {"scheduled_outcomes": len(rows), "functional_passes": sum(r["functional_pass"] for r in rows),
            "valid_functional_passes": sum(r["valid_functional_pass"] for r in rows),
            "integrity_passes": sum(r["integrity_pass"] for r in rows),
            "budget_compliant_outcomes": sum(r["budget_compliant"] for r in rows),
            "treatment_compliant_outcomes": sum(r["treatment_compliant"] for r in rows),
            "groups_passed": sum(r["assessment"]["groups_passed"] for r in rows),
            "groups_total": sum(r["assessment"]["groups_total"] for r in rows),
            "groups_observed": sum(r["assessment"]["groups_observed"] for r in rows),
            "grading_timeouts": sum(r["private_grading"]["timed_out"] for r in rows),
            "grading_schema_errors": sum(bool(r["assessment"]["schema_violations"]) for r in rows)}


def summarize_arms(final_rows, rows):
    result = {"navigation": {}, "handoff": {}}
    for condition in preparation.NAV_CONDITIONS:
        group = [r for r in final_rows if r["family"] == "navigation" and r["condition"] == condition]
        result["navigation"][condition] = {"quality": quality_totals(group), "metrics": aggregate_stage_rows(group),
            "all_physical_attempt_metrics": aggregate_stage_rows(r for r in rows.values() if r["family"] == "navigation" and r["condition"] == condition),
            "per_run_authored_output_tokens": distribution(r["metrics"]["authored_output_tokens_o200k"] for r in group),
            "per_run_elapsed_seconds": distribution(r["metrics"]["elapsed_seconds"] for r in group),
            "required_tool_met_outcomes": sum(r["tool_use"]["required_tool_met"] for r in group),
            "stage_ids": [r["stage_id"] for r in group]}
    for condition in preparation.FINAL_CONDITIONS:
        group = [r for r in final_rows if r["family"] == "final" and r["condition"] == condition]
        charged = [rows[sid] for r in group for sid in r["charged_pipeline_metrics"]["charged_stage_ids"]]
        result["handoff"][condition] = {"quality": quality_totals(group), "final_stage_metrics": aggregate_stage_rows(group),
            "charged_pipeline_metrics": aggregate_stage_rows(charged),
            "all_physical_attempt_pipeline_metrics": aggregate_stage_rows(row for row in rows.values()
                if row["family"] == "draft" or (row["family"] == "note" and row["condition"] == "note_" + condition)
                or (row["family"] == "final" and row["condition"] == condition)),
            "charged_stage_ids": [r["stage_id"] for r in charged],
            "per_pipeline_authored_output_tokens": distribution(r["charged_pipeline_metrics"]["authored_output_tokens_o200k"] for r in group),
            "per_pipeline_elapsed_seconds": distribution(r["charged_pipeline_metrics"]["elapsed_seconds"] for r in group),
            "actual_draft_groups_achieved": sum(r["preservation"]["actual_draft_groups_achieved_count"] for r in group),
            "achieved_draft_groups_retained": sum(r["preservation"]["achieved_draft_groups_retained_count"] for r in group),
            "regressed_achieved_draft_groups": sum(len(r["preservation"]["regressed_achieved_draft_groups"]) for r in group),
            "stage1_groups_newly_fixed": sum(len(r["preservation"]["stage1_groups_newly_fixed"]) for r in group),
            "pipeline_integrity_passes": sum(r["charged_pipeline_metrics"]["pipeline_integrity_pass"] for r in group),
            "pipeline_budget_compliant_outcomes": sum(r["charged_pipeline_metrics"]["pipeline_budget_compliant"] for r in group)}
    return result


def collect(workspace, output):
    workspace, output = Path(workspace).resolve(), Path(output).resolve()
    control, _, _ = preparation.roots(workspace)
    if output.exists():
        raise CollectionGateError("Refusing to overwrite an existing assessment directory")
    # The gate precedes metrics collection and every candidate execution.
    manifest = read(control / "manifest.json")
    contexts = require_all_frozen(manifest)
    preparation.verify_freeze(workspace)
    frozen = read(control / "freeze.json")
    for context in contexts.values():
        if output.is_relative_to(Path(context["stage"]["project"]).resolve()) or output.is_relative_to(Path(context["stage"]["log_dir"]).resolve()):
            raise CollectionGateError("Assessment output cannot be inside a solver project or recorder log")
    if output.is_relative_to(FIXTURE) or output.is_relative_to(control):
        raise CollectionGateError("Assessment output cannot overwrite frozen fixture/control inputs")
    # Fixed author-defined denominators are validated before any private run.
    total_groups = sum(len(requirement_groups(c["stage"]["family"], c["stage"]["scenario"])) for c in contexts.values() if c["primary_final_outcome"])
    if total_groups != 528:
        raise CollectionGateError("Expected 528 named final requirement observations, got " + str(total_groups))
    output.mkdir(parents=True)
    for name in ("manifest.json", "freeze.json", "COMMON.md"):
        shutil.copyfile(control / name, output / ("controller_" + name))
    rows = {sid: audit_stage(sid, context, frozen["frozen_at_utc"]) for sid, context in contexts.items()}
    attachment_audit = audit_attachments(manifest, contexts, rows)
    replacement_audit = audit_capture_replacements(manifest, contexts, rows)
    for sid, context in contexts.items():
        snapshot_stage(sid, context, rows[sid], output)
    # Compute local and upstream integrity in producer-before-consumer order.
    for family in ("navigation", "draft", "note", "final"):
        for sid, row in rows.items():
            if row["family"] != family:
                continue
            row["integrity_violations"].extend(row["attachment_violations"])
            row["local_integrity_pass"] = not row["integrity_violations"]
            row["attachment_integrity_pass"] = not row["attachment_violations"]
            row["upstream_integrity_pass"] = all(rows[p]["integrity_pass"] for p in row["parent_stage_ids"])
            row["integrity_pass"] = row["local_integrity_pass"] and row["upstream_integrity_pass"]
            row["local_treatment_compliant"] = row["treatment_compliant"]
            row["upstream_treatment_compliant"] = all(rows[p]["treatment_compliant"] for p in row["parent_stage_ids"])
            row["treatment_compliant"] = row["local_treatment_compliant"] and row["upstream_treatment_compliant"]
    all_final_ids = sorted(sid for sid, row in rows.items() if row["family"] in FINAL_FAMILIES)
    all_draft_ids = sorted(sid for sid, row in rows.items() if row["family"] == "draft")
    all_note_ids = sorted(sid for sid, row in rows.items() if row["family"] == "note")
    primary_ids = sorted(sid for sid, context in contexts.items() if context["primary_stage"])
    final_ids = sorted(sid for sid, context in contexts.items() if context["primary_final_outcome"])
    draft_ids = sorted(set(all_draft_ids) & set(primary_ids))
    note_ids = sorted(set(all_note_ids) & set(primary_ids))
    supplementary_ids = sorted(set(rows)-set(primary_ids))
    supplementary_final_ids = sorted(set(all_final_ids)-set(final_ids))
    freeze_receipt = output / "all_candidates_frozen_before_grading.json"
    write(freeze_receipt, {"schema_version": 1, "frozen_at_utc": now(), "scheduled_final_outcomes": 24,
        "physical_stage_count": len(rows), "physical_final_candidate_count": len(all_final_ids),
        "physical_draft_stage_count": len(all_draft_ids), "physical_note_stage_count": len(all_note_ids),
        "final_stage_ids": all_final_ids, "primary_final_stage_ids": final_ids,
        "primary_draft_stage_ids": draft_ids, "primary_note_stage_ids": note_ids,
        "primary_stage_ids": primary_ids, "supplementary_stage_ids": supplementary_ids,
        "supplementary_final_stage_ids": supplementary_final_ids, "capture_replacement_audit": replacement_audit,
        "controller_manifest_sha256": sha(control / "manifest.json"), "fixture_freeze_sha256": sha(control / "freeze.json"),
        "collector_sha256": sha(Path(__file__)), "attachment_audit": attachment_audit,
        "stages": [{"stage_id": sid, "family": row["family"], "snapshot": row["snapshot"],
                    "receipt_sha256": row["receipt_sha256"], "metrics": row["metrics"],
                    "integrity_pass": row["integrity_pass"], "integrity_violations": row["integrity_violations"]}
                   for sid, row in sorted(rows.items())], **NATIVE_NULLS})
    # This is the first point where private candidate execution is permitted.
    for sid in all_final_ids + all_draft_ids:
        row = rows[sid]
        grading = run_private_grade(row, contexts[sid], output, freeze_receipt)
        row["private_grading"] = grading
        row["assessment"] = grading["assessment"]
        row["functional_pass"] = row["assessment"]["functional_pass"]
        if not grading["grading_copy_source_unchanged"] or not grading["grading_copy_protected_inputs_unchanged"]:
            row["integrity_violations"].append("Candidate assessment copy changed source/protected inputs during private evaluation")
            row["local_integrity_pass"] = row["integrity_pass"] = False
    postgrading_errors = []
    try:
        preparation.verify_freeze(workspace)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        postgrading_errors.append(str(exc))
    # Verify original solver trees and saved snapshots after assessment copies ran.
    for sid, context in contexts.items():
        row, receipt = rows[sid], context["receipt"]
        binding, project = receipt["task_binding"], Path(context["stage"]["project"])
        try:
            unchanged = (recorder.source_hashes(project, binding["source_paths"], binding["source_helper_dirs"]) == receipt["final_source_hashes"]
                and recorder.protected_hashes(project, binding["protected_public_paths"]) == receipt["final_protected_hashes"]
                and recorder.work_artifact_hashes(project) == receipt["final_work_artifact_hashes"]
                and sha(project / "_benchmark/work/receipt.json") == row["receipt_sha256"])
            tree = Path(row["snapshot"]["candidate_path"])
            snapshot_unchanged = all((tree / rel).is_file() and sha(tree / rel) == value for rel, value in row["snapshot"]["file_hashes"].items())
        except (OSError, ValueError, KeyError):
            unchanged = snapshot_unchanged = False
        row["original_candidate_unchanged_during_collection"] = unchanged
        row["saved_snapshot_unchanged_during_grading"] = snapshot_unchanged
        if not unchanged or not snapshot_unchanged or postgrading_errors:
            row["integrity_violations"].append("Post-assessment original/snapshot/controller integrity check failed")
            row["local_integrity_pass"] = False
    for family in ("navigation", "draft", "note", "final"):
        for sid, row in rows.items():
            if row["family"] != family:
                continue
            row["upstream_integrity_pass"] = all(rows[parent]["integrity_pass"] for parent in row["parent_stage_ids"])
            row["integrity_pass"] = row["local_integrity_pass"] and row["upstream_integrity_pass"]
            if family != "note":
                row["valid_functional_pass"] = row["functional_pass"] and row["integrity_pass"]
    for sid in all_final_ids:
        row = rows[sid]
        if row["family"] == "final":
            row["preservation"] = preservation(row, rows[row["parent_stage_ids"][0]])
        row["charged_pipeline_metrics"] = charge_pipeline(row, rows)
    final_rows = [rows[sid] for sid in final_ids]
    draft_rows = [rows[sid] for sid in draft_ids]
    note_rows = [rows[sid] for sid in note_ids]
    supplementary_rows = [rows[sid] for sid in supplementary_ids]
    supplementary_graded_rows = [row for row in supplementary_rows if row["family"] != "note"]
    result = {"schema_version": 1, "collected_at_utc": now(), "workspace": str(workspace),
        "collector_sha256": sha(Path(__file__)), "all_candidates_frozen_receipt": str(freeze_receipt),
        "all_candidates_frozen_receipt_sha256": sha(freeze_receipt),
        "scheduled_final_outcomes": 24, "planned_physical_stage_count": 36, "physical_stage_count": len(rows),
        "physical_final_candidate_count": len(all_final_ids), "shared_drafts": 4, "note_stages": 8,
        "physical_draft_stages": len(all_draft_ids), "physical_note_stages": len(all_note_ids),
        "final_requirement_observations": 528, "draft_requirement_observations": 48,
        "summary": summarize_arms(final_rows, rows), "final_quality": quality_totals(final_rows),
        "draft_quality": quality_totals(draft_rows), "physical_metrics": aggregate_stage_rows(rows.values()),
        "final_rows": final_rows, "draft_rows": draft_rows, "note_rows": note_rows,
        "supplementary_rows": supplementary_rows, "supplementary_quality": quality_totals(supplementary_graded_rows),
        "supplementary_note_compliance": [{"stage_id": row["stage_id"], "note": row["note"],
                                           "treatment_compliant": row["treatment_compliant"],
                                           "capture_complete": row["capture_complete"]}
                                          for row in supplementary_rows if row["family"] == "note"],
        "capture_replacement_audit": replacement_audit,
        "primary_metric_capture_complete": all(rows[sid]["capture_complete"] for sid in primary_ids),
        "physical_metric_capture_complete": all(row["capture_complete"] for row in rows.values()),
        "compromised_capture_stage_ids": [sid for sid, row in rows.items() if not row["capture_complete"]],
        "repair_accounting_scope": "Primary rows use complete replacement outcomes. Physical and all-attempt costs retain original recorded payloads; disclosed unrecorded original payloads remain unavailable and are never estimated.",
        "paired_contrasts": paired_contrasts(final_rows), "attachment_audit": attachment_audit,
        "postgrading_controller_integrity_errors": postgrading_errors,
        "controller_private_grading_seconds": sum(row["private_grading"]["elapsed_seconds"] for row in rows.values() if "private_grading" in row),
        "measurement_scope": recorder.AUTHOR_SCOPE,
        "physical_accounting": "Every physical stage once; sum of parallel task clocks is agent work time, not study elapsed wall time",
        "policy_accounting": "Each handoff policy is charged its actual shared draft + policy-specific note + final solver; never add the two policy totals to obtain physical cost",
        "failure_interpretation": "Nonzero operations include deliberate diagnostics, validation refusals and budget rejections; they are not automatically agent mistakes",
        "measurement_gaps": "Malformed transport requests rejected before recorder entry are outside the recorded payload metric. Any solver disclosure remains in the complete final_report; missing usage is never reconstructed as native tokens.",
        "cluster_limitation": CLUSTER_LIMITATION, "native_usage_available": False, **NATIVE_NULLS}
    for sid, row in rows.items():
        write(output / "stages" / sid / "result.json", row)
    write(output / "summary.json", result)
    return result


def print_summary(result):
    def number(value, decimals=0):
        return "unknown" if value is None else f"{value:,.{decimals}f}"
    print(f"Frozen study: 24 primary final outcomes, {len(result['supplementary_rows'])} supplementary attempts, 4 actual drafts, 8 note stages; all private grading followed the saved final freeze.")
    for family, arms in result["summary"].items():
        for condition, arm in arms.items():
            quality = arm["quality"]
            metric = arm["metrics"] if family == "navigation" else arm["charged_pipeline_metrics"]
            print(f"{family}/{condition}: valid {quality['valid_functional_passes']}/{quality['scheduled_outcomes']}; "
                  f"groups {quality['groups_passed']}/{quality['groups_total']}; "
                  f"authored output {number(metric['authored_output_tokens_o200k'])}; work seconds {number(metric['elapsed_seconds'],1)}; "
                  f"integrity {quality['integrity_passes']}/{quality['scheduled_outcomes']}; final budgets {quality['budget_compliant_outcomes']}/{quality['scheduled_outcomes']}")
    physical = result["physical_metrics"]
    print(f"Physical {result['physical_stage_count']}-stage cost: {number(physical['authored_output_tokens_o200k'])} recorded authored-output tokens; "
          f"{number(physical['elapsed_seconds'],1)} summed task seconds; audit violations {physical['recorder_audit_violations']}.")
    for contrast in result["paired_contrasts"]:
        stats = contrast["paired_delta_distributions"]
        token, elapsed, groups = (stats[name] for name in ("authored_output_token_delta", "elapsed_seconds_delta", "groups_passed_delta"))
        print(f"Paired {contrast['family']} {contrast['treatment']}-{contrast['baseline']} (4 pairs): "
              f"output median {number(token['median'])} [{number(token['min'])}, {number(token['max'])}]; "
              f"seconds median {number(elapsed['median'],1)} [{number(elapsed['min'],1)}, {number(elapsed['max'],1)}]; "
              f"groups median {number(groups['median'],1)} [{number(groups['min'])}, {number(groups['max'])}].")
    print("Native input/output/reasoning usage: unavailable. Two scenario clusters per family; no significance claim.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = collect(args.workspace, args.output)
    except (CollectionGateError, OSError, ValueError, KeyError, TypeError) as exc:
        print("Collection stopped: " + str(exc) + ". No checker runs before the complete freeze gate; any completed artifacts remain in the output directory.", file=sys.stderr)
        return 2
    print_summary(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

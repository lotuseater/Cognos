#!/usr/bin/env python3
"""Apply the audited Serena reporting erratum without recollection or grading.

The original collector only recognized adapter options in the outer argv, so it
misclassified four recorded ``python -c`` wrappers. This helper consumes the
independent static audit and checks its frozen evidence. It never imports the
collector, recorder, adapter, candidate, or private checker, and never executes a
captured command. Only a new summary is written; all original files stay intact.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import hashlib
import json
from pathlib import Path
import re


REPO = Path(__file__).resolve().parents[1]
EXPECTED_CALLS = {
    "navigation__graph_snapshot_query__r1__serena": 2,
    "navigation__graph_snapshot_query__r2__serena": 3,
    "navigation__working_memory_batch__r1__serena": 2,
    "navigation__working_memory_batch__r2__serena": 1,
}
ROW_COLLECTIONS = ("final_rows", "draft_rows", "note_rows", "supplementary_rows")
NATIVE_FIELDS = {"model_input_tokens", "model_output_tokens", "reasoning_tokens"}
CORRECTIONS_KEY = "provenance_corrections"
VERIFICATION_METHOD = (
    "Independent static resolution of the recorded python -c wrapper; no command "
    "replay; all linked artifacts hash-bound to frozen receipt"
)


class ErratumError(ValueError):
    """Evidence or the permitted reporting-only scope could not be established."""


def require(condition, message):
    if not condition:
        raise ErratumError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def equal(actual, expected, label):
    require(canonical(actual) == canonical(expected), label + " mismatch")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON key: " + key)
            result[key] = value
        return result

    def invalid(value):
        raise ErratumError("Non-finite JSON value: " + value)

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


class Evidence:
    """Read-only hash checks, retained for a final pre-write immutability check."""

    def __init__(self):
        self.hashes = {}
        self.snapshot_memberships = {}

    def read(self, path, expected=None):
        path = Path(path).resolve(strict=True)
        data = path.read_bytes()
        digest = sha(data)
        if expected is not None:
            require(isinstance(expected, str) and re.fullmatch(r"[a-f0-9]{64}", expected),
                    "Invalid expected SHA-256: " + str(path))
            require(digest == expected, "SHA-256 mismatch: " + str(path))
        require(path not in self.hashes or self.hashes[path] == digest,
                "Evidence changed while reading: " + str(path))
        self.hashes[path] = digest
        return data

    def json(self, path, expected=None):
        return parse(self.read(path, expected))

    def snapshot(self, root, files):
        root = Path(root).resolve(strict=True)
        actual = set()
        for path in root.rglob("*"):
            require(not path.is_symlink(), "Snapshot contains a symlink: " + str(path))
            if path.is_file():
                actual.add(path.relative_to(root).as_posix())
        equal(sorted(actual), sorted(files), "Frozen snapshot membership: " + str(root))
        self.snapshot_memberships[root] = set(files)
        for relative, digest in files.items():
            path = (root / relative).resolve(strict=True)
            require(path.is_relative_to(root), "Snapshot path escapes its root")
            self.read(path, digest)

    def recheck(self):
        for path, expected in self.hashes.items():
            require(sha(path.read_bytes()) == expected, "Input changed before export: " + str(path))
        for root, expected in self.snapshot_memberships.items():
            actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
            require(actual == expected and not any(p.is_symlink() for p in root.rglob("*")),
                    "Snapshot membership changed before export: " + str(root))


def all_rows(summary):
    rows = [row for collection in ROW_COLLECTIONS for row in summary[collection]]
    require(len({row["stage_id"] for row in rows}) == len(rows), "Duplicate physical stage")
    return rows


def verify_frozen_summary(summary, evidence):
    """Validate saved inputs and results only; do not rerun any assessment."""
    frozen = evidence.json(summary["all_candidates_frozen_receipt"],
                           summary["all_candidates_frozen_receipt_sha256"])
    rows = all_rows(summary)
    require(len(rows) == summary["physical_stage_count"], "Physical denominator mismatch")
    require(len(summary["final_rows"]) == summary["scheduled_final_outcomes"], "Final denominator mismatch")
    frozen_rows = {row["stage_id"]: row for row in frozen["stages"]}
    require(len(frozen_rows) == len(frozen["stages"]), "Duplicate freeze stage")
    equal(sorted(frozen_rows), sorted(row["stage_id"] for row in rows), "Frozen stage set")
    receipts = {}
    for row in rows:
        sid, snapshot = row["stage_id"], row["snapshot"]
        frozen_row = frozen_rows[sid]
        equal(frozen_row["snapshot"], snapshot, sid + " frozen snapshot metadata")
        equal(frozen_row["receipt_sha256"], row["receipt_sha256"], sid + " frozen receipt digest")
        equal(frozen_row["metrics"], row["metrics"], sid + " frozen measurements")
        directory = Path(snapshot["directory"])
        equal(Path(snapshot["candidate_path"]).resolve().as_posix(),
              (directory / "candidate").resolve().as_posix(), sid + " snapshot location")
        equal(evidence.json(directory / "snapshot.json"), snapshot, sid + " snapshot manifest")
        equal(evidence.json(directory / "result.json"), row, sid + " original collected result")
        receipt = evidence.json(directory / "solver_receipt.json", row["receipt_sha256"])
        require(receipt["frozen"] is True and receipt["task_id"] == sid,
                sid + " has no matching frozen receipt")
        equal(snapshot["receipt_sha256"], row["receipt_sha256"], sid + " snapshot receipt digest")
        equal(snapshot["source_hashes"], receipt["final_source_hashes"], sid + " frozen source hashes")
        evidence.read(directory / "config.json", row["config_sha256"])
        evidence.snapshot(snapshot["candidate_path"], snapshot["file_hashes"])
        for relative, digest in snapshot["source_hashes"].items():
            equal(snapshot["file_hashes"].get(relative), digest, sid + " source in snapshot")
        if "private_grading" in row:
            grading = row["private_grading"]
            equal(evidence.json(directory / "private_assessment.json"), grading, sid + " original grading")
            equal(grading["all_candidates_frozen_receipt_sha256"],
                  summary["all_candidates_frozen_receipt_sha256"], sid + " grading freeze binding")
            for stream in ("stdout", "stderr"):
                evidence.read(directory / ("grading." + stream + ".bytes"), grading[stream + "_sha256"])
        receipts[sid] = receipt
    return receipts


def option(argv, name):
    require(argv.count(name) == 1 and argv.index(name) + 1 < len(argv), "Invalid audited option " + name)
    return argv[argv.index(name) + 1]


def verify_stage(row, audit, frozen_receipt, evidence):
    sid = row["stage_id"]
    require(sid in EXPECTED_CALLS and row["family"] == "navigation" and row["condition"] == "serena"
            and row["primary_stage"] is True and row["primary_final_outcome"] is True
            and not row["parent_stage_ids"], "Correction is not an audited primary navigation stage")
    equal(row["charged_pipeline_metrics"]["charged_stage_ids"], [sid], sid + " parent charging")
    require(audit["verification_pass"] is True and audit["checks"]
            and all(value is True for value in audit["checks"].values()), sid + " failed independent audit")
    equal(audit["original_tool_use"], row["tool_use"], sid + " original tool classification")
    equal(audit["original_classification"],
          {key: row[key] for key in ("local_treatment_compliant", "treatment_compliant")},
          sid + " original treatment classification")
    equal(audit["corrected_classification"],
          {key: True for key in ("required_tool_met", "local_treatment_compliant",
                                "treatment_compliant", "pipeline_treatment_compliant")},
          sid + " audited correction scope")
    equal(audit["retained_integrity_violations"], row["integrity_violations"], sid + " retained integrity findings")
    # In erratum schema 1 this field retains the original integrity-pass value;
    # False is expected for the known wizard_state.db membership violation.
    equal(audit["source_integrity_unchanged"], row["integrity_pass"], sid + " retained integrity status")
    require(row["upstream_treatment_compliant"] is True, sid + " unexpected upstream treatment edit")

    project, logdir = Path(row["project"]).resolve(), Path(row["log_dir"]).resolve()
    equal(audit["config_path"], row["config_path"], sid + " config path")
    equal(audit["config_sha256"], row["config_sha256"], sid + " config digest")
    config = evidence.json(audit["config_path"], audit["config_sha256"])
    configured = config["serena"]
    for audit_key, value in (("configured_project", str(project)), ("configured_python", configured["python"]),
                             ("configured_adapter", configured["adapter"]),
                             ("configured_state", configured["isolated_state"]),
                             ("allowed_tools", configured["allowed_tools"])):
        equal(audit[audit_key], value, sid + " " + audit_key)
    evidence.read(audit["configured_adapter"], audit["configured_adapter_sha256"])
    equal(Path(audit["receipt_path"]).resolve().as_posix(), (logdir / "receipt.json").as_posix(), sid + " log receipt path")
    equal(audit["receipt_sha256"], row["receipt_sha256"], sid + " audited receipt digest")
    equal(evidence.json(audit["receipt_path"], audit["receipt_sha256"]), frozen_receipt, sid + " log receipt")
    evidence.read(project / "_benchmark/work/receipt.json", row["receipt_sha256"])

    sequence = audit["operation_sequence"]
    operations = frozen_receipt["operation_log"]
    matching = [op for op in operations if op["sequence"] == sequence]
    require(len(matching) == 1, sid + " ambiguous operation anchor")
    operation = matching[0]
    folder = logdir / ("operation_%03d" % sequence)
    for stem, filename in (("request", "request.json"), ("record", "record.json"), ("stdout", "stdout.bytes")):
        equal(Path(audit[stem + "_path"]).resolve().as_posix(), (folder / filename).as_posix(), sid + " " + stem + " location")
        evidence.read(audit[stem + "_path"], audit[stem + "_sha256"])
    request = evidence.json(audit["request_path"], operation["request_sha256"])
    equal(evidence.json(audit["record_path"]), operation, sid + " receipt operation")
    following = [op for op in operations if op["sequence"] == sequence + 1]
    bound_record = following[0]["previous_record_sha256"] if following else frozen_receipt["final_record_sha256"]
    equal(audit["record_sha256"], bound_record, sid + " operation chain digest")
    equal(audit["stdout_sha256"], operation["artifacts"]["stdout.bytes"]["sha256"], sid + " stdout binding")
    require(operation["subprocess_executed"] is True and operation["returncode"] == 0
            and not operation["timed_out"] and not operation["rejected"], sid + " adapter did not succeed")
    equal(request["command"], operation["command"], sid + " recorded command")

    argv = audit["actual_adapter_argv"]
    require(isinstance(argv, list) and all(isinstance(item, str) for item in argv), sid + " invalid audited argv")
    equal(argv[:2], [configured["python"], configured["adapter"]], sid + " adapter interpreter")
    for flag, value in (("--project", str(project)), ("--state-dir", configured["isolated_state"]),
                        ("--requests", audit["requests_path"]), ("--output", audit["response_path"])):
        equal(option(argv, flag), value, sid + " " + flag)
    for stem in ("requests", "response"):
        path = Path(audit[stem + "_path"]).resolve()
        require(path.is_relative_to(project / "_benchmark/work"), sid + " provider artifact outside work directory")
        relative = path.relative_to(project).as_posix()
        equal(audit[stem + "_sha256"], frozen_receipt["final_work_artifact_hashes"].get(relative),
              sid + " frozen " + stem + " artifact")
        equal(audit[stem + "_sha256"], row["snapshot"]["file_hashes"].get(relative), sid + " snapshot " + stem)
        evidence.read(path, audit[stem + "_sha256"])
    requested = evidence.json(audit["requests_path"])
    report_bytes = evidence.read(audit["response_path"])
    report = parse(report_bytes)
    require(report_bytes.strip() in evidence.read(audit["stdout_path"]), sid + " provider report not captured in stdout")
    require(report["backend"] == "actual_serena_python_api_lsp" and report["project"] == str(project)
            and report["inference_calls"] == 0 and report.get("initialization_error") is None,
            sid + " provider provenance mismatch")
    equal(audit["report_backend"], report["backend"], sid + " backend")
    equal(audit["report_source_commit"], report["serena_source_commit"], sid + " provider commit")
    equal(audit["report_languages"], report["languages"], sid + " provider languages")
    require(report["languages"] == ["python"] and len(report["calls"]) == len(requested) == EXPECTED_CALLS[sid],
            sid + " audited call count mismatch")
    calls = []
    for call, wanted in zip(report["calls"], requested):
        equal({key: call[key] for key in ("tool", "arguments")}, wanted, sid + " actual/requested call")
        require(call["tool"] in configured["allowed_tools"] and call["ok"] is True
                and isinstance(call["raw"], str), sid + " unsuccessful or undeclared provider call")
        relative = call["arguments"].get("relative_path")
        require(isinstance(relative, str) and (project / relative).resolve().is_relative_to(project),
                sid + " navigation path outside assigned project")
        calls.append({"tool": call["tool"], "arguments": call["arguments"], "ok": True,
                      "elapsed_seconds": call.get("elapsed_seconds"), "error": call.get("error")})
    equal(audit["calls"], calls, sid + " audited calls")
    equal(audit["successful_calls"], len(calls), sid + " successful calls")

    original = row["tool_use"]
    allowed_old_errors = [] if sid != "navigation__graph_snapshot_query__r2__serena" else [
        "Serena evidence operation 4: Expected one command option --project"]
    equal(original["policy_violations"], allowed_old_errors, sid + " collector limitation")
    entry = {"sequence": sequence, "command": request["command"], "request_sha256": audit["request_sha256"],
             "returncode": 0, "subprocess_executed": True, "calls": calls, "verified": True, "errors": [],
             "report_path": audit["response_path"], "report_sha256": audit["response_sha256"],
             "requests_path": audit["requests_path"], "requests_sha256": audit["requests_sha256"],
             "serena_version": report.get("serena_version"), "serena_source_commit": report["serena_source_commit"],
             "backend": report["backend"], "languages": report["languages"],
             "initialization_error": report.get("initialization_error"), "adapter_elapsed_seconds": report.get("elapsed_seconds"),
             "verification_method": VERIFICATION_METHOD, "resolved_adapter_argv": argv}
    corrected = copy.deepcopy(original)
    corrected.update(required_tool_met=True, policy_violations=[], tool_policy_compliant=True,
                     recorded_serena_adapter_attempts=1, verified_serena_calls=len(calls),
                     successful_serena_calls=len(calls), serena_evidence=[entry])
    equal(audit["corrected_tool_use"], corrected, sid + " corrected tool metadata")
    return corrected


def allowed_paths(summary):
    paths = [("summary", "navigation", "serena", "required_tool_met_outcomes"),
             ("summary", "navigation", "serena", "quality", "treatment_compliant_outcomes"),
             ("final_quality", "treatment_compliant_outcomes")]
    found = set()
    for index, row in enumerate(summary["final_rows"]):
        if row["stage_id"] in EXPECTED_CALLS:
            found.add(row["stage_id"])
            paths.extend(("final_rows", index, field) for field in
                         ("tool_use", "local_treatment_compliant", "treatment_compliant"))
            paths.append(("final_rows", index, "charged_pipeline_metrics", "pipeline_treatment_compliant"))
    equal(sorted(found), sorted(EXPECTED_CALLS), "Audited primary stage set")
    return paths


def invariant_projection(summary, paths):
    result = copy.deepcopy(summary)
    result.pop(CORRECTIONS_KEY, None)
    for path in paths:
        parent = result
        for key in path[:-1]:
            parent = parent[key]
        require(path[-1] in parent, "Allowed metadata field is missing: " + str(path))
        parent[path[-1]] = "<audited metadata>"
    return canonical(result)


def assert_only_allowed_changes(original, corrected):
    paths = allowed_paths(original)
    require(invariant_projection(original, paths) == invariant_projection(corrected, paths),
            "Change outside allowed provenance/treatment metadata")
    return sha(invariant_projection(original, paths))


def verify_native_nulls(value):
    if isinstance(value, dict):
        for key, item in value.items():
            require(key not in NATIVE_FIELDS or item is None, "Native usage must remain null: " + key)
            verify_native_nulls(item)
    elif isinstance(value, list):
        for item in value:
            verify_native_nulls(item)


def apply_erratum(summary_path, erratum_path, output_path=None):
    summary_path, erratum_path = Path(summary_path).resolve(), Path(erratum_path).resolve()
    output_path = Path(output_path or summary_path.with_name("audited_summary.json")).resolve()
    require(output_path != summary_path and not output_path.exists(), "Refusing to overwrite an existing file")
    evidence = Evidence()
    audit = evidence.json(erratum_path)
    require(audit["schema_version"] == 1, "Unsupported erratum schema")
    equal(Path(audit["original_summary_path"]).resolve().as_posix(), summary_path.as_posix(), "Original summary path")
    original = evidence.json(summary_path, audit["original_summary_sha256"])
    require(CORRECTIONS_KEY not in original, "Input is already an audited derivative")
    equal(audit["original_collector_sha256"], original["collector_sha256"], "Frozen collector digest")
    evidence.read(audit["collector_path"], original["collector_sha256"])
    require(original["native_usage_available"] is False, "Unexpected native usage availability")
    verify_native_nulls(original)
    rows = all_rows(original)
    for row in rows:
        for root in (row["project"], row["log_dir"], row["snapshot"]["directory"]):
            require(not output_path.is_relative_to(Path(root).resolve()), "Output may not modify an original stage tree")
    require(not output_path.is_relative_to(summary_path.parent / "grading_work"), "Output may not modify grading copies")
    receipts = verify_frozen_summary(original, evidence)
    audits = {stage["stage_id"]: stage for stage in audit["stages"]}
    require(len(audits) == len(audit["stages"]), "Duplicate audited stage")
    equal(sorted(audits), sorted(EXPECTED_CALLS), "Erratum stage scope")
    equal(audit["verified_stage_count"], 4, "Audited stage count")
    equal(audit["verified_successful_serena_calls"], sum(EXPECTED_CALLS.values()), "Audited call total")
    corrected = copy.deepcopy(original)
    for row in corrected["final_rows"]:
        if row["stage_id"] not in audits:
            continue
        row["tool_use"] = verify_stage(row, audits[row["stage_id"]], receipts[row["stage_id"]], evidence)
        row["local_treatment_compliant"] = row["treatment_compliant"] = True
        row["charged_pipeline_metrics"]["pipeline_treatment_compliant"] = True
    for summary, old in ((original, True), (corrected, False)):
        group = [row for row in summary["final_rows"] if row["stage_id"] in EXPECTED_CALLS]
        arm = summary["summary"]["navigation"]["serena"]
        values = ((arm, "required_tool_met_outcomes", sum(row["tool_use"]["required_tool_met"] for row in group)),
                  (arm["quality"], "treatment_compliant_outcomes", sum(row["treatment_compliant"] for row in group)),
                  (summary["final_quality"], "treatment_compliant_outcomes",
                   sum(row["treatment_compliant"] for row in summary["final_rows"])))
        for target, key, value in values:
            if old:
                equal(target[key], value, "Original aggregate " + key)
            else:
                target[key] = value
    retained = next(row for row in corrected["final_rows"]
                    if row["stage_id"] == "navigation__working_memory_batch__r2__serena")
    require(retained["project_membership_pass"] is False and retained["integrity_pass"] is False
            and retained["valid_functional_pass"] is False
            and any("wizard_state.db" in violation for violation in retained["project_membership_violations"]),
            "The known wizard_state.db membership violation must remain")
    projection_sha = assert_only_allowed_changes(original, corrected)
    helper_sha = sha(evidence.read(Path(__file__)))
    corrected[CORRECTIONS_KEY] = [{
        "kind": "audited_serena_wrapper_provenance_erratum", "schema_version": 1,
        "applied_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_summary_path": str(summary_path), "source_summary_sha256": audit["original_summary_sha256"],
        "erratum_path": str(erratum_path), "erratum_sha256": evidence.hashes[erratum_path],
        "helper_sha256": helper_sha, "reason": audit["reason"], "scope": audit["scope"],
        "corrected_stage_ids": sorted(EXPECTED_CALLS), "successful_serena_calls_by_stage": EXPECTED_CALLS,
        "allowed_metadata_paths": ["/" + "/".join(map(str, path)) for path in allowed_paths(original)],
        "unchanged_projection_sha256": projection_sha, "verified_input_files": len(evidence.hashes),
        "originals_overwritten": False, "candidate_or_checker_executed": False,
        "preserved": ["functional scores and grading", "native-null fields", "token and time metrics",
                      "budget and source integrity", "parent charging", "frozen receipts and snapshots",
                      "wizard_state.db membership violation"],
    }]
    assert_only_allowed_changes(original, corrected)
    verify_native_nulls(corrected)
    evidence.recheck()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as destination:
        json.dump(corrected, destination, indent=2, sort_keys=True, allow_nan=False)
        destination.write("\n")
    return corrected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=REPO.parent / "cognos-codex-multistep-assessment/summary.json")
    parser.add_argument("--erratum", type=Path, default=REPO / "docs/evals/codex_multistep_2026_11/serena_provenance_erratum.json")
    parser.add_argument("--output", type=Path, help="Distinct new JSON path; defaults to audited_summary.json beside the original")
    args = parser.parse_args()
    try:
        result = apply_erratum(args.summary, args.erratum, args.output)
    except (ErratumError, OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, "Provenance correction refused: " + str(exc) + "\n")
    print(json.dumps({"output": str((args.output or args.summary.with_name("audited_summary.json")).resolve()),
                      "corrected_stages": 4, "successful_serena_calls": 8,
                      "final_treatment_compliant_outcomes": result["final_quality"]["treatment_compliant_outcomes"],
                      "unchanged_projection_sha256": result[CORRECTIONS_KEY][0]["unchanged_projection_sha256"]}))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Export compact, traceable tables from the frozen multistep assessment."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def compact(row):
    metric = row["metrics"]
    assessment = row.get("assessment", {})
    return {
        "stage_id": row["stage_id"],
        "family": row["family"],
        "scenario": row["scenario"],
        "condition": row["condition"],
        "logical_replicate": row.get("logical_replicate", row["replicate"]),
        "physical_replicate": row["replicate"],
        "primary_final_outcome": row["primary_final_outcome"],
        "capture_complete": row["capture_complete"],
        "authored_output_tokens_o200k": metric["authored_output_tokens_o200k"],
        "elapsed_seconds": metric["elapsed_seconds"],
        "substantive_operations": metric["substantive_operations"],
        "public_check_invocations": metric["public_check_invocations"],
        "failed_operations": metric["failed_operations"],
        "truncated_responses": metric["truncated_responses"],
        "authored_output_tokens_by_kind": metric["authored_output_tokens_by_kind"],
        "time_to_first_successful_public_check_seconds": metric.get("time_to_first_successful_public_check_seconds"),
        "final_public_check_matches_source": metric.get("final_public_check_matches_source"),
        "groups_passed": assessment.get("groups_passed"),
        "groups_total": assessment.get("groups_total"),
        "failed_group_keys": assessment.get("failed_group_keys"),
        "functional_pass": row.get("functional_pass"),
        "integrity_pass": row["integrity_pass"],
        "integrity_violations": row["integrity_violations"],
        "valid_functional_pass": row.get("valid_functional_pass"),
        "budget_compliant": row["budget_compliant"],
        "treatment_compliant": row["treatment_compliant"],
        "parent_stage_ids": row["parent_stage_ids"],
        "tool_use": row["tool_use"],
        "note": row.get("note"),
        "preservation": row.get("preservation"),
        "charged_pipeline_metrics": row.get("charged_pipeline_metrics"),
        "receipt_sha256": row["receipt_sha256"],
    }


def number(value, digits=0):
    return "unknown" if value is None else f"{value:,.{digits}f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assessment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.assessment.read_text())
    assert data["scheduled_final_outcomes"] == 24
    assert len(data["final_rows"]) == 24
    assert data["primary_metric_capture_complete"]
    assert not data["native_usage_available"]
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    keys = ("collected_at_utc", "scheduled_final_outcomes", "planned_physical_stage_count",
            "physical_stage_count", "physical_final_candidate_count", "shared_drafts",
            "physical_note_stages", "final_requirement_observations", "draft_requirement_observations",
            "summary", "final_quality", "draft_quality", "physical_metrics", "paired_contrasts",
            "primary_metric_capture_complete", "physical_metric_capture_complete",
            "compromised_capture_stage_ids", "repair_accounting_scope", "measurement_scope",
            "physical_accounting", "policy_accounting", "cluster_limitation", "native_usage_available")
    export = {key: data[key] for key in keys}
    export.update(schema_version=1,
                  source_summary_sha256=hashlib.sha256(args.assessment.read_bytes()).hexdigest(),
                  source_freeze_sha256=data["all_candidates_frozen_receipt_sha256"],
                  model_input_tokens=None, model_output_tokens=None, reasoning_tokens=None)
    if "provenance_corrections" in data:
        export["provenance_corrections"] = data["provenance_corrections"]
    for kind in ("final", "draft", "note", "supplementary"):
        export[kind + "_rows"] = [compact(row) for row in data[kind + "_rows"]]
    (output / "metrics.json").write_text(json.dumps(export, indent=2) + "\n")

    lines = ["# Multistep Codex measurements", "",
             "Generated from the frozen assessment. Output counts are exact o200k_base counts of recorded canonical authored payloads, not native/provider usage. Times are sums of measured agent-stage clocks, not parallel end-to-end latency.", "",
             "## Condition totals", "",
             "| Family / condition | Functional tasks | Integrity-valid tasks | Requirement groups | Recorded output tokens | Summed seconds |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for family, arms in data["summary"].items():
        for condition, arm in arms.items():
            q = arm["quality"]
            m = arm["metrics"] if family == "navigation" else arm["charged_pipeline_metrics"]
            lines.append(f"| {family} / {condition} | {q['functional_passes']}/{q['scheduled_outcomes']} | {q['valid_functional_passes']}/{q['scheduled_outcomes']} | {q['groups_passed']}/{q['groups_total']} | {number(m['authored_output_tokens_o200k'])} | {number(m['elapsed_seconds'],3)} |")
    lines += ["", "Handoff totals charge each actual shared draft, corresponding note attempt and continuation. Both policy totals include the same four drafts and must not be added to infer physical cost.", "",
              "## Every primary final outcome", "",
              "| Task | Repetition | Condition | Groups | Stage output tokens | Stage seconds | Integrity | Treatment delivered |",
              "| --- | ---: | --- | ---: | ---: | ---: | --- | --- |"]
    for row in data["final_rows"]:
        q, m = row["assessment"], row["metrics"]
        lines.append(f"| {row['scenario']} | {row.get('logical_replicate',row['replicate'])} | {row['condition']} | {q['groups_passed']}/{q['groups_total']} | {number(m['authored_output_tokens_o200k'])} | {number(m['elapsed_seconds'],3)} | {row['integrity_pass']} | {row['treatment_compliant']} |")
    lines += ["", "## Paired differences", "",
              "Treatment minus baseline. Each comparison has four pairs but only two distinct scenarios. Handoff differences charge the full draft + note + continuation pipeline.", "",
              "| Treatment / baseline | Case | Repetition | Output-token delta | Seconds delta | Requirement-group delta |",
              "| --- | --- | ---: | ---: | ---: | ---: |"]
    for contrast in data["paired_contrasts"]:
        for pair in contrast["pairs"]:
            lines.append(f"| {contrast['treatment']} / {contrast['baseline']} | {pair['scenario']} | {pair['replicate']} | {number(pair['authored_output_token_delta'])} | {number(pair['elapsed_seconds_delta'],3)} | {pair['groups_passed_delta']} |")
    lines += ["", "## Ancillary and supplementary stages", "",
              "| Stage | Recorded output tokens | Seconds | Complete capture | Integrity | Note delivered |",
              "| --- | ---: | ---: | --- | --- | --- |"]
    for key in ("draft_rows", "note_rows", "supplementary_rows"):
        for row in data[key]:
            m = row["metrics"]
            note = row.get("note")
            delivered = ("yes" if note["note_exists"] else "missing") if note else "not a note stage"
            lines.append(f"| {row['stage_id']} | {number(m['authored_output_tokens_o200k'])} | {number(m['elapsed_seconds'],3)} | {row['capture_complete']} | {row['integrity_pass']} | {delivered} |")
    (output / "measurements.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"final_rows": len(export["final_rows"]),
                      "physical_stages": data["physical_stage_count"],
                      "metrics": str(output / "metrics.json"),
                      "tables": str(output / "measurements.md")}))


if __name__ == "__main__":
    main()

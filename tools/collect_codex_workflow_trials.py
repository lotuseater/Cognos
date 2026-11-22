#!/usr/bin/env python3
"""Freeze all 48 broader Codex outcomes, then assess correctness and measured cost.

Controller-only. Refuses to grade before every final condition is submitted.
Reference solutions are never copied into solver roots or used to repair answers.
"""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from codex_observed_tool import source_hashes
from summarize_codex_metrics import aggregate, measure_task, SUM_FIELDS

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO/"tests/fixtures/codex_workflows"
SUFFIXES = {".py", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".js", ".mjs", ".ts", ".json"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n")


def quality_groups(case, validation, assessment):
    base = validation.get("baseline_full", validation.get("checks", {}).get("project_full"))
    old = {g["name"]: g["passed"] for g in base["groups"]}
    current = {g["name"]: g["passed"] for g in assessment.get("groups", [])}
    mapping = case.get("requirement_groups", case.get("check_mapping", []))
    critical = {g["name"] for g in mapping if g.get("critical_invariant")}
    preservation = {g["name"] for g in mapping if "preservation" in g.get("behavior_tags", [])}
    old_pass = {k for k,v in old.items() if v}
    old_fail = set(old)-old_pass
    return {"original_groups_passed":len(old_pass), "original_groups_failed":len(old_fail),
            "previously_passing_groups_preserved":sum(bool(current.get(n)) for n in old_pass),
            "regressed_groups":sorted(n for n in old_pass if not current.get(n)),
            "previously_failing_groups_fixed":sum(bool(current.get(n)) for n in old_fail),
            "critical_groups_total":len(critical),
            "critical_groups_failed":sorted(n for n in critical if not current.get(n)),
            "semantically_tagged_preservation_groups":len(preservation),
            "semantically_tagged_preservation_failures":sorted(n for n in preservation if not current.get(n)),
            "failure_details":[g for g in assessment.get("groups", []) if not g["passed"]],
            "note":"Previously passing/failing are measured original-program groups, not interchangeable with semantic new/preservation labels. Critical tags are author-defined and not comparable severity weights across families."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--control", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--grading-timeout", type=float, default=90)
    args = p.parse_args()
    control, output = args.control.resolve(), args.output.resolve()
    if output.exists():
        raise SystemExit("Refusing to overwrite an assessment")
    manifest, freeze = read(control/"manifest.json"), read(control/"freeze.json")
    if sha(control/"manifest.json") != freeze["manifest_sha256"]:
        raise SystemExit("Preparation manifest changed")
    for rel, expected in freeze["fixture_files"].items():
        if sha(FIXTURE/rel) != expected:
            raise SystemExit("Frozen fixture changed: "+rel)
    configs = []
    for key, item in manifest["configs"].items():
        cfgpath = Path(item["path"])
        if sha(cfgpath) != item["sha256"]:
            raise SystemExit("Frozen config changed: "+key)
        cfg = read(cfgpath)
        if not (Path(cfg["condition_root"])/"FINAL.json").is_file():
            raise SystemExit("Unsubmitted stage: "+key)
        configs.append(cfg)
    if sum(len(c["task_order"]) for c in configs if c["stage"] == "final") != 48:
        raise SystemExit("Wrong scheduled denominator")
    attachments = {stage:read(control/(stage+"_attachment.json")) for stage in ("review", "memory")}
    output.mkdir(parents=True)
    frozen, ancillary = [], []
    # Freeze all final candidates and metrics before the first private execution.
    for cfg in configs:
        mechanism, condition = cfg["mechanism"], cfg["condition"]
        shutil.copyfile(Path(cfg["condition_root"])/"FINAL.json", output/(mechanism+"__"+condition+"__FINAL.json"))
        for task in cfg["task_order"]:
            project, logdir = Path(cfg["task_paths"][task]), Path(cfg["log_paths"][task])
            initial = manifest["inputs"][f"{mechanism}/{condition}/{task}"]
            measured = measure_task(project, logdir, initial["initial_git_commit"],
                                    cfg["maximum_substantive_operations_per_task"], cfg["maximum_elapsed_seconds_per_task"])
            measured.update(mechanism=mechanism, stage=cfg["stage"])
            if cfg["stage"] != "final":
                if cfg["stage"] == "note":
                    note = project/"_benchmark/work/handoff.txt"
                    measured.update(note_characters=len(note.read_text()), note_sha256=sha(note),
                                    note_length_compliant=len(note.read_text()) <= 1200,
                                    note_read_operations=measured["operation_kinds"].get("read",0)+measured["operation_kinds"].get("search",0))
                ancillary.append(measured)
                continue
            meta = read(project/"_benchmark/TASK_METADATA.json")
            allowed = set(meta["editable_files"])
            parents = {str(Path(n).parent) for n in allowed}
            violations = []
            for rel, expected in initial["public_hashes"].items():
                if rel in allowed:
                    continue
                if not (project/rel).is_file() or sha(project/rel) != expected:
                    violations.append("Changed protected public input: "+rel)
            if sha(project/"_benchmark/TASK_METADATA.json") != initial["metadata_sha256"]:
                violations.append("Changed task metadata")
            current = source_hashes(project)
            for path in (project/"project").rglob("*"):
                if not path.is_file() or "__pycache__" in path.parts or path.suffix not in SUFFIXES:
                    continue
                rel = path.relative_to(project).as_posix()
                if rel not in allowed:
                    if rel in initial["public_hashes"] or not meta["new_production_helpers_allowed"] or str(Path(rel).parent) not in parents:
                        violations.append("Disallowed production file: "+rel)
                current.setdefault(rel, sha(path))
            receipt = read(project/"_benchmark/work/receipt.json")
            if current != receipt["final_source_hashes"]:
                violations.append("Frozen source hashes do not match submitted tree")
            # Verify stage attachment identity, including measured notes/drafts.
            for stage, attachment in attachments.items():
                matching = [r for r in attachment["records"] if r["case_id"]==task and r["target_condition"]==condition]
                for attached in matching:
                    if stage == "memory" and sha(project/"_benchmark/handoff.txt") != attached["note_sha256"]:
                        violations.append("Handoff changed after attachment")
            dest = output/mechanism/condition/task
            dest.mkdir(parents=True)
            patch = subprocess.check_output(["git","diff","--binary",initial["initial_git_commit"],"--","project"],cwd=project)
            (dest/"candidate.patch").write_bytes(patch)
            for rel in current:
                target=dest/"candidate"/rel
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(project/rel,target)
            shutil.copyfile(project/"_benchmark/work/receipt.json",dest/"solver_receipt.json")
            row={"mechanism":mechanism,"condition":condition,"task":task,"project":str(project),
                 "source_hashes":current,"integrity_violations":violations,"metrics":measured,
                 "initial_git_commit":initial["initial_git_commit"],"patch_sha256":sha(dest/"candidate.patch")}
            write(dest/"freeze.json",row)
            frozen.append(row)
    write(output/"candidates_frozen_before_grading.json",{
        "frozen_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fixture_freeze_sha256":sha(control/"freeze.json"),"scheduled_final_outcomes":48,
        "candidates":frozen,"ancillary_stages":ancillary})
    results=[]
    for row in frozen:
        mechanism,condition,task=row["mechanism"],row["condition"],row["task"]
        project=Path(row["project"])
        dest=output/mechanism/condition/task
        resultpath=dest/"assessment.json"
        command=[sys.executable,str(FIXTURE/"cases"/task/"private_check.py"),"--project",str(project/"project"),"--result",str(resultpath)]
        timeout=False
        try:
            proc=subprocess.run(command,cwd=project,capture_output=True,timeout=args.grading_timeout)
            stdout,stderr,rc=proc.stdout,proc.stderr,proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout,stderr,rc,timeout=exc.stdout or b"",exc.stderr or b"",None,True
        (dest/"grading.stdout.txt").write_bytes(stdout)
        (dest/"grading.stderr.txt").write_bytes(stderr)
        assessment=read(resultpath) if resultpath.exists() else {}
        unchanged=all((project/p).is_file() and sha(project/p)==h for p,h in row["source_hashes"].items())
        integrity=not row["integrity_violations"] and unchanged and not row["metrics"]["recorder_audit_violations"]
        case=read(FIXTURE/"cases"/task/"case.json")
        validation=read(FIXTURE/"cases"/task/"validation.json")
        measured=row["metrics"]
        # Charge measured upstream work once to each comparison policy.
        upstream=None
        if mechanism=="cognos_independent_review":
            upstream=next(r for r in ancillary if r["task_id"]==task and r["condition"]=="shared_draft")
        elif mechanism=="codex_task_memory":
            note_condition="generic_note" if condition=="generic_memory" else "structured_note"
            upstream=next(r for r in ancillary if r["task_id"]==task and r["condition"]==note_condition)
        charged={k:measured[k]+(upstream[k] if upstream else 0) for k in SUM_FIELDS}
        charged["upstream_condition"]=upstream["condition"] if upstream else None
        row.update(groups_passed=assessment.get("groups_passed",0),groups_total=10,
                   functional_pass=bool(assessment.get("fully_passing")) and rc==0,
                   integrity_pass=integrity,source_unchanged_during_grading=unchanged,
                   grading_returncode=rc,grading_timeout=timeout,
                   quality=quality_groups(case,validation,assessment),charged_metrics=charged)
        row["valid_functional_pass"]=row["functional_pass"] and integrity
        write(dest/"result.json",row)
        results.append(row)
    summary={}
    for cfg in configs:
        if cfg["stage"]!="final":continue
        key=cfg["mechanism"]+"/"+cfg["condition"]
        rows=[r for r in results if r["mechanism"]==cfg["mechanism"] and r["condition"]==cfg["condition"]]
        m=aggregate([r["metrics"] for r in rows])
        m.update(valid_functional_passes=sum(r["valid_functional_pass"] for r in rows),
                 groups_passed=sum(r["groups_passed"] for r in rows),groups_total=30,
                 integrity_passes=sum(r["integrity_pass"] for r in rows),
                 regressed_groups=sum(len(r["quality"]["regressed_groups"]) for r in rows),
                 critical_groups_failed=sum(len(r["quality"]["critical_groups_failed"]) for r in rows),
                 charged_metrics={k:sum(r["charged_metrics"][k] for r in rows) for k in SUM_FIELDS})
        summary[key]=m
    write(output/"summary.json",{"schema_version":1,"summary":summary,"results":results,
                                   "ancillary_stages":ancillary,
                                   "physical_metrics":aggregate([r["metrics"] for r in results]+ancillary),
                                   "model_input_tokens":None,"model_output_tokens":None,
                                   "measurement_scope":"Observable tool text and clocks, not native model usage",
                                   "finished_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()})
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()

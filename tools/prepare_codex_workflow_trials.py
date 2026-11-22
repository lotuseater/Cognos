#!/usr/bin/env python3
"""Materialize public-only paired Codex workflow trials before inference.

The private fixture remains in this repository; solver copies are made from an
explicit hash-checked allowlist. Review drafts and memory notes are separate
measured stages, attached later by a controller without consulting private grades.
"""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


COMMON = '''# Measured coding workflow trial

Implement the three tasks in your assigned config, in its listed order. The user
authorized these coding experiments. This is a fresh solver context. Do not
delegate, push, run another model, inspect sibling conditions, previous studies,
private checks, references, authoring files, or controller-only metadata.

Read this common file and your config as bootstrap. Thereafter every substantive
task read, search, edit, diagnostic, helper call and test uses the recorder below.
Work only in your assigned task roots and their own recorder log directories.
The recorder itself is an explicitly allowed tool, not a source of task answers.
All task source and underlying public evidence are available to both policies.
Solve the implementation; a plan, a receipt, or a selected artifact alone is not
a completed coding outcome. Follow your config's specific workflow policy.

## Task procedure

1. Start the recorder BEFORE reading the task. Send kind=start, task_id and
   condition from the config. Do not reset clocks or delete failed operations.
2. Read issue.md and _benchmark/TASK_METADATA.json. Production source is under
   project/. Public evidence is under assets/. Honor the declared production edit
   scope; never change the issue, public checker, evidence or task metadata.
3. Use ordinary source search, implementation and verification. Budgets are in
   the config: normally 20 substantive commands, 360 seconds and three controlling
   public-check invocations. One meaningful command/query is one operation; avoid
   packing unrelated work into one command. Focused diagnostic scripts are fine.
   A recorded ledger or handoff write also counts. Do not bypass an exhausted
   budget. Partial work remains in the scheduled denominator.
4. Public checks use kind=test, controlling_public_check=true, and command:
   ["python","public_check.py","--project","project","--result",
    "_benchmark/work/public_N.json"]. Mark every controlling invocation this way.
   The checker imports/compiles the real candidate source. Public success does
   not establish private correctness. Normal custom diagnostics are permitted.
5. Finish with kind=finish and a completion_note describing work, checks and any
   uncertainty. This freezes source hashes and writes _benchmark/work/receipt.json.
   Do not modify frozen source. Tell the controller after each frozen task.
6. After all three tasks write FINAL.json at the condition root, listing receipt
   paths in order, limitations, failures outside the recorder, interruptions,
   and a frozen confirmation. This final manifest is administrative.

## Recorder

Use the Python and recorder paths in the config. For EVERY invocation pass that
task's project/log paths and the config's --max-operations and --max-seconds.
Feed exactly one JSON request through stdin, using a safely quoted heredoc:

    PYTHON RECORDER --project TASK --log-dir LOG --max-operations 20 --max-seconds 360 <<'JSON'
    {"kind":"read","purpose":"Inspect relevant source","command":["cat","project/example.py"]}
    JSON

The actual command is a JSON array, executed without a shell. Recorded python -c
scripts can edit files. Use _benchmark/work for diagnostics, scratch files and
ledgers. Its directory already exists. Requested timeouts are bounded by the
remaining task clock. Wait for a pending operation before dependent work.
In functions.exec display only exec_command.output, so the measured returned text
matches what you see. No direct unrecorded source reads or writes after bootstrap.

Start: {"kind":"start","task_id":"ID","condition":"YOUR_CONDITION"}
Finish: {"kind":"finish","completion_note":"Changes, checks, limitations"}
Other kinds: read, search, edit, test, diagnostic, navigation. Helpers count as
navigation or diagnostic. Returned text is capped at 24,000 characters with a
pointer to saved full output; rereading raw output is another recorded operation.

The recorder measures task time and observable request/returned text with the
o200k_base encoding. These text-volume proxies are NOT native model input/output,
reasoning, billing tokens, or complete conversation usage. Do not invent those.
No Graphify/Serena is needed in this separate workflow study. Follow only your
assigned workflow, with normal tools and the supplied public assets.
'''

POLICIES = {
    "cognos_hypothesis": (
        "ordinary", "Diagnose and repair normally using the public contract, source and tests. You may use any ordinary checks you find useful.",
        "hypotheses", "Before the first production edit, record at least two plausible competing explanations for the observed defect in _benchmark/work/hypotheses.json. Link each to a concrete observation or distinguishing check. Use the observations to choose a repair; update the short ledger when a hypothesis is rejected. Then implement and verify the entire contract. The ledger is not a correctness certificate."),
    "probabilistic_selection": (
        "ordinary", "Inspect the available candidate edits and their public evidence as useful, choose an approach, and implement the complete requested behavior with ordinary verification.",
        "conservative_selection", "Before adopting a candidate edit, explicitly check its eligibility for the current source/task, whether executed checks regress behavior, and what the evidence actually supports. Preserve the incumbent on ties, invalid evidence or unsupported improvements; you may still implement a new complete repair. Record the selection decision and observed evidence in _benchmark/work/selection.json. Available candidates are partial and their historical receipts do not certify the complete contract."),
    "probabilistic_provenance": (
        "ordinary", "Inspect available implementation artifacts and evidence as useful; repair the complete contract using ordinary source and test work.",
        "provenance", "Before relying on a report, check task identity, candidate/source hashes, checker identity and actual artifact bytes. Track identical copies and derived reports as dependent observations, not independent confirmations. Record a concise evidence registry in _benchmark/work/evidence_registry.json with accepted/rejected claims and reasons. Do not invent confidence weights. Implement and verify the full contract."),
    "wizard_diagnostics": (
        "ordinary", "Use the supplied raw diagnostic log as useful to diagnose and implement the complete contract, with ordinary source inspection and verification.",
        "bounded_diagnostics", "Before repairing source, run the supplied treatment_helper.py on assets/diagnostics.raw.log to obtain a bounded source-linked diagnostic summary. Read raw log/source when the summary is incomplete. Record the real helper invocation and output, and implement/verify the complete contract. The helper organizes executed public failures; it does not supply a fix."),
    "wizard_recovery": (
        "ordinary", "Continue the interrupted implementation using the supplied artifacts and receipts as useful. Inspect, recover or repair source with ordinary tools and verify the complete contract.",
        "validated_recovery", "Before choosing any saved artifact, run treatment_helper.py to inventory its task/checker identity, current hashes, missing files and syntax. Inspect the real output and source; only recover bytes whose provenance supports using them, then finish the complete implementation. A valid artifact or historical public pass is not proof of full correctness. Record the recovery decision in _benchmark/work/recovery_decision.json."),
    "slava_contracts": (
        "ordinary", "Implement the stated behavior across both components with ordinary source inspection and tests. Both implementations must honor the public contract.",
        "executable_contracts", "Before changing production code, derive concrete boundary cases and differential/metamorphic checks from the public contract, then execute them against the current Python and JavaScript components. Use this evidence to repair both implementations; rerun the relevant checks against final source. Cross-component agreement alone is insufficient if both violate the contract."),
    "codex_task_memory": (
        "generic_memory", "Read the measured generic handoff note at _benchmark/handoff.txt. Continue the latest request, honoring active requirements in assets/history.md. The complete history remains available for lookup. Implement and verify normally.",
        "structured_memory", "Read the measured structured task-memory note at _benchmark/handoff.txt. Continue the latest request, honoring active requirements in assets/history.md. The complete history remains available for lookup. Implement and verify normally."),
    "cognos_independent_review": (
        "author_review", "You are the original draft author continuing with your own context. Review and repair the frozen shared draft for the complete public contract. Use the same revision budget as the independent reviewer. Check substantive correctness and regressions with ordinary tools; retain correct code where appropriate.",
        "independent_review", "You are a fresh independent reviewer/repairer receiving a real frozen Codex draft. Review and repair it for the complete public contract within the revision budget. Check substantive correctness and regressions with ordinary tools; retain correct code where appropriate. You do not receive the draft author's hidden reasoning."),
}


def git_init(root):
    for command in (["git", "init", "-q"], ["git", "add", "."],
                    ["git", "-c", "user.name=Experiment Controller", "-c",
                     "user.email=experiment@localhost", "commit", "-q", "-m", "Frozen public trial input"]):
        subprocess.run(command, cwd=root, check=True, capture_output=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, required=True)
    args = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    fixture = repo / "tests/fixtures/codex_workflows"
    work = args.workspace.resolve()
    trial = work / "cognos-codex-workflow-trials"
    logs = work / "cognos-codex-workflow-logs"
    control = work / "cognos-codex-workflow-control"
    if trial.exists() or control.exists():
        raise SystemExit("Refusing to overwrite an existing experiment")
    allow = json.loads((fixture / "public_bundle_allowlist.json").read_text())
    grouped = {}
    for case in allow["cases"]:
        grouped.setdefault(case["mechanism"], []).append(case)
        root = fixture / "cases" / case["case_id"]
        for item in case["shared_public_files"] + case["treatment_only_files"]:
            if sha(root / item["path"]) != item["sha256"]:
                raise SystemExit("Public allowlist hash mismatch: " + str(root/item["path"]))
        v = json.loads((root / "validation.json").read_text())
        ref = v.get("reference_full", v.get("checks", {}).get("reference_full"))
        if not ref or not ref["fully_passing"] or ref["groups_total"] != 10:
            raise SystemExit("Reference gate failed: " + case["case_id"])
    control.mkdir(parents=True)
    (control / "COMMON.md").write_text(COMMON)
    recorder = repo / "tools/codex_observed_tool.py"
    py = work / "cognos-deps/metrics-venv/bin/python"
    manifest = {"schema_version": 1, "planned_final_outcomes": 48,
                "planned_scenarios": 24, "model_override": None,
                "trial_root": str(trial), "log_root": str(logs), "configs": {}, "inputs": {}}

    def materialize(case, target, treatment=False, note=False):
        source = fixture / "cases" / case["case_id"]
        target.mkdir(parents=True)
        names = []
        for item in case["shared_public_files"]:
            name = item["path"]
            if note and name not in {"issue.md", "assets/history.md"}:
                continue
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source/name, dest)
            names.append(name)
        if treatment and not note:
            for item in case["treatment_only_files"]:
                shutil.copyfile(source/item["path"], target/item["path"])
                names.append(item["path"])
        (target / "_benchmark/work").mkdir(parents=True)
        meta = {"task_id": case["case_id"], "language": case["language"],
                "editable_files": [] if note else case["allowed_production_paths"],
                "new_production_helpers_allowed": case["new_production_helpers_allowed"] if not note else False,
                "new_helper_scope": "Existing allowed production directories only; no new subdirectories",
                "public_groups": case["public_groups"],
                "protected_public_paths": names,
                "helper_invocation": case["helper_invocation"] if treatment else None,
                "private_correctness_available": False}
        write(target/"_benchmark/TASK_METADATA.json", meta)
        (target / ".gitignore").write_text("__pycache__/\n*.pyc\n_benchmark/work/\n")
        git_init(target)
        manifest["inputs"][str(target.relative_to(trial))] = {
            "public_hashes": {n: sha(target/n) for n in names},
            "metadata_sha256": sha(target/"_benchmark/TASK_METADATA.json"),
            "initial_git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=target, text=True).strip()}

    def config(mechanism, condition, cases, policy, operations=20, seconds=360, stage="final", treatment=False, note=False):
        rel = f"{mechanism}/{condition}"
        root = trial / rel
        order = [c["case_id"] for c in cases]
        for c in cases:
            materialize(c, root/c["case_id"], treatment=treatment, note=note)
        value = {"mechanism": mechanism, "condition": condition, "stage": stage,
                 "condition_root": str(root), "task_order": order,
                 "task_paths": {n: str(root/n) for n in order},
                 "log_paths": {n: str(logs/rel/n) for n in order},
                 "workflow_policy": policy,
                 "maximum_substantive_operations_per_task": operations,
                 "maximum_elapsed_seconds_per_task": seconds,
                 "maximum_public_checker_invocations_per_task": 3,
                 "recorder_python": str(py), "recorder": str(recorder),
                 "common_instructions": str(control/"COMMON.md"),
                 "must_wait_for_controller_attachment": mechanism in {"codex_task_memory", "cognos_independent_review"} and stage == "final"}
        if note:
            value.update(note_character_limit=1200, maximum_read_operations_per_task=3,
                         note_output="_benchmark/work/handoff.txt")
        path = control / f"{mechanism}__{condition}.json"
        write(path, value)
        manifest["configs"][rel] = {"path": str(path), "sha256": sha(path), "stage": stage}

    for mech, rows in sorted(grouped.items()):
        rows.sort(key=lambda c: c["case_id"])
        a, pa, b, pb = POLICIES[mech]
        config(mech, a, rows, pa, 12 if mech == "cognos_independent_review" else 20,
               240 if mech == "cognos_independent_review" else 360)
        config(mech, b, rows[1:]+rows[:1], pb, 12 if mech == "cognos_independent_review" else 20,
               240 if mech == "cognos_independent_review" else 360, treatment=True)
        if mech == "cognos_independent_review":
            config(mech, "shared_draft", rows,
                   "Create a real initial implementation of each complete public contract with ordinary source editing and verification. You have ten operations and three minutes per task. Freeze your best draft even if incomplete. Do not inspect any revision copy. After all three drafts, stop; the controller may later ask you to self-review exact copies with a fresh revision clock.",
                   operations=10, seconds=180, stage="draft")
        if mech == "codex_task_memory":
            generic = "Read the supplied simulated conversation history and current issue; write a useful concise handoff note for another coder continuing the work. Maximum 1,200 characters per note, including whitespace. You may read up to three times per scenario, with a two-minute clock. Do not implement source or invent completed work. Save _benchmark/work/handoff.txt through a recorded edit and freeze."
            structured = "Read the supplied simulated conversation history and current issue; write a task-memory note with explicit active request, mandatory constraints/corrections, progress/remaining work, and evidence/source pointers. Maximum 1,200 characters including all fields and whitespace. You may read up to three times per scenario, with a two-minute clock. Do not implement source or invent completed work. Save _benchmark/work/handoff.txt through a recorded edit and freeze."
            config(mech, "generic_note", rows, generic, 4, 120, "note", note=True)
            config(mech, "structured_note", rows[1:]+rows[:1], structured, 4, 120, "note", note=True)

    freeze = {"schema_version": 1, "frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "no_solver_inference_before_freeze": True,
              "fixture_files": {p.relative_to(fixture).as_posix(): sha(p) for p in sorted(fixture.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'},
              "protocol_sha256": sha(repo/"docs/research/codex_workflow_protocol_2026_11.md"),
              "metrics_protocol_sha256": sha(repo/"docs/research/codex_metrics_protocol_2026_11.md"),
              "recorder_sha256": sha(recorder), "materializer_sha256": sha(Path(__file__)),
              "common_sha256": sha(control/"COMMON.md"),
              "policies": POLICIES,
              "coding_model_identity": "Inherited Codex collaboration configuration; no override; exact serving model/usage not exposed",
              "statistical_unit": "One three-case context per mechanism/condition; not independent repeated samples"}
    write(control/"manifest.json", manifest)
    freeze["manifest_sha256"] = sha(control/"manifest.json")
    write(control/"freeze.json", freeze)
    print(json.dumps({"status": "frozen", "final_outcomes":48, "configs":len(manifest["configs"]),
                      "task_copies":len(manifest["inputs"]), "freeze_sha256":sha(control/"freeze.json"),
                      "control":str(control)}))


if __name__ == "__main__":
    main()

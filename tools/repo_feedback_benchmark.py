#!/usr/bin/env python3
"""Frozen, small-model experiment: one bounded repair with executable feedback.

This is a lightweight controller around the real Cognos runtime, not an execution
of Pi/Codex or the Cognos TeamOrchestrator. Public examples are visible to every
arm. Hidden checks are evaluated only after all model calls and selections end.
The shared initial response is charged to each repair policy in policy totals,
but is generated physically once. Token ceilings are not measured token usage.
The original marker-envelope run is preserved separately. --candidate-envelope
code-fence supports an explicitly post-discovery diagnostic rerun on the same
tasks; changing an envelope does not make those tasks fresh held-out validation.

Example:
  python tools/repo_feedback_benchmark.py --binary build-cognos/cognos_coding_benchmark \
      --model /absolute/model.gguf --llama-cli /absolute/seeded-cli \
      --output /absolute/new-results-directory
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

import coding_benchmark as base


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TASKS = REPO_ROOT / "tests" / "fixtures" / "repo_feedback_tasks.json"
POLICIES = ["initial512", "self_review", "execution_feedback", "direct1024"]
INITIAL_CAP = REPAIR_CAP = 512
CONTROL_CAP = 1024


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load_fixture(path: Path, expected_task_count: int = 8) -> dict:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    if fixture.get("schema_version") != 1 or len(fixture.get("tasks", [])) != expected_task_count:
        raise ValueError(f"this frozen experiment requires exactly {expected_task_count} tasks")
    identifiers = [task["id"] for task in fixture["tasks"]]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("duplicate task identifiers")
    for task in fixture["tasks"]:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", task["id"]):
            raise ValueError("unsafe task identifier")
        for group in ("public_tests", "hidden_tests"):
            labels = [test["label"] for test in task[group]]
            if not labels or len(set(labels)) != len(labels):
                raise ValueError("missing or duplicate check labels")
            for test in task[group]:
                compile(test["code"], "<fixture-check>", "exec")
        base.extract_code(task["reference_solution"], task["function"])
    return fixture


def task_contract(fixture: dict, task: dict) -> str:
    examples = "\n".join("- " + example for example in task["public_examples"])
    return (task["contract"] + "\n\nPublic development examples:\n" + examples +
            "\n\n" + fixture["generation_instruction"])


def public_diagnostics(attempt: dict) -> list[str]:
    # Only public-check data and runtime/extraction errors are permitted here.
    failures = [test for test in attempt["public"]["tests"] if not test["passed"]]
    return [(test["label"] + ": " + test.get("error", "check failed"))[:160]
            for test in failures[:3]]


def repair_prompt(contract: str, current: str, feedback: list[str] | None,
                  envelope: str = "markers") -> str:
    if envelope == "markers":
        candidate = ("Current candidate (verbatim between markers):\n"
                     "BEGIN_CURRENT_CANDIDATE\n" + current + "\nEND_CURRENT_CANDIDATE")
    elif envelope == "code-fence":
        candidate = "Current candidate (verbatim Python code):\n```python\n" + current + "\n```"
    else:
        raise ValueError("unknown candidate envelope")
    common = (contract + "\n\n" + candidate + "\n\n"
              "The public development checks did not all pass.\n")
    if feedback is None:
        detail = ("Independently review the current candidate against the contract, public "
                  "examples, boundary cases, and input-mutation requirements.")
    else:
        detail = "Actual public-check diagnostics:\n" + "\n".join("- " + item for item in feedback)
    return (common + detail + "\n\nRepair the candidate. Return the complete corrected "
            "implementation only, using the same output format.\n")


def failed_checks(task: dict, group: str, error: str) -> dict:
    return {"tests": [{"label": test["label"], "passed": False, "error": error}
                      for test in task[group]],
            "assertion_groups_passed": 0, "assertion_groups_total": len(task[group]),
            "all_passed": False, "resource_limits_applied": False, "process": None}


def grade(attempt: dict, task: dict, group: str, timeout: float) -> dict:
    directory = Path(attempt["directory"]) / group.replace("_tests", "")
    directory.mkdir()
    code_path = Path(attempt["directory"]) / "candidate.py"
    if not attempt["generation_ok"] or not code_path.exists():
        report = failed_checks(task, group, attempt.get("error", attempt["status"]))
    else:
        report = base.grade_code(code_path.read_text(encoding="utf-8"),
                                 {"function": task["function"], "tests": task[group]},
                                 directory, timeout)
    base.write_json(directory / "checks.json", report)
    return report


def validate_references(fixture: dict, timeout: float) -> dict:
    counts = {"tasks": len(fixture["tasks"]), "public_groups": 0, "hidden_groups": 0,
              "model_calls": 0}
    with tempfile.TemporaryDirectory(prefix="cognos-feedback-reference-") as temporary:
        for task in fixture["tasks"]:
            for group in ("public_tests", "hidden_tests"):
                directory = Path(temporary) / (task["id"] + "__" + group)
                directory.mkdir()
                report = base.grade_code(task["reference_solution"],
                                         {"function": task["function"], "tests": task[group]},
                                         directory, timeout)
                if not report["all_passed"]:
                    raise ValueError(json.dumps({"task": task["id"], "group": group,
                                                 "reference_failure": report}, indent=2))
                counts[group.replace("_tests", "_groups")] += report["assertion_groups_passed"]
    return counts


def run_generation(args: argparse.Namespace, task: dict, kind: str, prompt: str,
                   cap: int, storage: Path) -> dict:
    identifier = task["id"] + "__" + kind
    directory = args.output / identifier
    directory.mkdir()
    prompt_path, runtime_path = directory / "prompt.txt", directory / "runtime.json"
    prompt_path.write_text(prompt, encoding="utf-8")
    env = os.environ.copy()
    for name in ("COGNOS_EVAL_MODE", "COGNOS_ACTIVE_ADAPTER"):
        env.pop(name, None)
    env.update(COGNOS_REPO_ROOT=str(REPO_ROOT), COGNOS_STORAGE_ROOT=str(storage / identifier),
               COGNOS_LOCAL_MODEL=str(args.model), COGNOS_LLAMA_CLI=str(args.llama_cli),
               OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="4", MKL_NUM_THREADS="4")
    command = [str(args.binary), "--arm", "direct", "--prompt-file", str(prompt_path),
               "--output", str(runtime_path), "--max-tokens", str(cap)]
    attempt = {"id": identifier, "task_id": task["id"], "kind": kind,
               "directory": str(directory), "declared_output_ceiling": cap,
               "prompt_sha256": digest_text(prompt), "generation_ok": False,
               "runtime_calls_started": 0, "sum_declared_max_tokens": 0,
               "actual_token_count": None, "status": "not_started"}
    base.write_json(directory / "invocation.json", {"command": command,
                    "runtime_environment": {key: env[key] for key in
                        ("COGNOS_REPO_ROOT", "COGNOS_STORAGE_ROOT", "COGNOS_LOCAL_MODEL",
                         "COGNOS_LLAMA_CLI", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")}})
    try:
        process = base.run_process(command, REPO_ROOT, env, args.generation_timeout,
                                   directory / "generation.stdout.txt", directory / "generation.stderr.txt")
    except OSError as error:
        process = {"returncode": None, "timed_out": False, "elapsed_seconds": 0.0}
        attempt.update(status="launch_error", error=str(error))
    attempt["generation_process"] = process
    journal = base.collect_journal(Path(str(runtime_path) + ".calls.jsonl"))
    starts = [event for event in journal if event.get("event") == "start"]
    attempt["runtime_calls_started"] = len(starts)
    attempt["sum_declared_max_tokens"] = sum(event["effective_options"]["max_tokens"] for event in starts)
    answer = ""
    try:
        raw = json.loads(runtime_path.read_text(encoding="utf-8"))
        answer = raw["answer"]
        attempt["generation_ok"] = (raw["generation_ok"] and raw["runtime_call_count"] == 1 and
                                    process["returncode"] == 0 and not process["timed_out"])
        attempt["runtime_calls_started"] = max(len(starts), raw["runtime_call_count"])
        attempt["sum_declared_max_tokens"] = max(attempt["sum_declared_max_tokens"], raw["sum_declared_max_tokens"])
        if not attempt["generation_ok"]:
            errors = [call["response"]["error_message"] for call in raw["calls"]
                      if not call["response"]["ok"]]
            attempt.update(status="generation_failure", error="; ".join(errors) or "generation did not finish successfully")
        else:
            try:
                code, envelope = base.extract_code(answer, task["function"])
                (directory / "candidate.py").write_text(code, encoding="utf-8")
                attempt.update(status="code_extracted", extraction=envelope,
                               candidate_sha256=digest_text(code))
            except (SyntaxError, ValueError) as error:
                attempt.update(status="invalid_code", error=type(error).__name__ + ": " + str(error))
    except (OSError, ValueError, KeyError, TypeError) as error:
        attempt.update(status="generation_timeout" if process["timed_out"] else "invalid_runtime_result",
                       error=type(error).__name__ + ": " + str(error))
    (directory / "answer.txt").write_text(answer, encoding="utf-8")
    attempt["answer_sha256"] = digest_text(answer)
    attempt["public"] = grade(attempt, task, "public_tests", args.test_timeout)
    attempt["public_pass"] = attempt["public"]["all_passed"]
    base.write_json(directory / "attempt.json", attempt)
    print(json.dumps({"task": task["id"], "attempt": kind,
                      "public_pass": attempt["public_pass"],
                      "public_groups": attempt["public"]["assertion_groups_passed"],
                      "calls": attempt["runtime_calls_started"]}), flush=True)
    return attempt


def policy_summary(rows: list[dict]) -> dict:
    summary = {}
    for policy in POLICIES:
        selected = [row for row in rows if row["policy"] == policy]
        summary[policy] = {
            "tasks": len(selected), "full_passes": sum(row["full_pass"] for row in selected),
            "public_passes": sum(row["public_pass"] for row in selected),
            "hidden_passes": sum(row["hidden_pass"] for row in selected),
            "public_groups_passed": sum(row["public_groups_passed"] for row in selected),
            "hidden_groups_passed": sum(row["hidden_groups_passed"] for row in selected),
            "public_groups_total": sum(row["public_groups_total"] for row in selected),
            "hidden_groups_total": sum(row["hidden_groups_total"] for row in selected),
            "policy_calls_started": sum(row["policy_calls_started"] for row in selected),
            "policy_declared_token_ceiling": sum(row["policy_declared_token_ceiling"] for row in selected),
            "policy_generation_wall_seconds": sum(row["policy_generation_wall_seconds"] for row in selected),
            "repairs": sum(row["repair_performed"] for row in selected),
            "actual_token_count": None,
        }
    return summary


def main(*, default_tasks: Path = DEFAULT_TASKS, expected_task_count: int = 8,
         default_candidate_envelope: str = "markers", protocol_label: str | None = None,
         candidate_envelope_choices: tuple[str, ...] = ("markers", "code-fence"),
         entrypoint: Path | None = None, description: str | None = None) -> int:
    # Named configuration lets a fresh suite reuse the same generation, gating,
    # diagnostic and grading logic without changing the original CLI defaults.
    entrypoint = (entrypoint or Path(__file__)).resolve()
    controller = Path(__file__).resolve()
    parser = argparse.ArgumentParser(description=description or __doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("binary", "model", "llama-cli", "output"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--tasks", type=Path, default=default_tasks)
    parser.add_argument("--generation-timeout", type=float, default=180)
    parser.add_argument("--test-timeout", type=float, default=3)
    parser.add_argument("--cli-description", default="No hardware or seed claim supplied")
    parser.add_argument("--candidate-envelope", choices=candidate_envelope_choices,
                        default=default_candidate_envelope,
                        help="current-candidate framing; recorded explicitly in the frozen manifest")
    parser.add_argument("--validate-fixtures", action="store_true")
    args = parser.parse_args()
    if args.generation_timeout <= 0 or args.test_timeout <= 0:
        parser.error("timeouts must be positive")
    fixture = load_fixture(args.tasks, expected_task_count)
    validation = validate_references(fixture, args.test_timeout)
    if args.validate_fixtures:
        print(json.dumps(validation, indent=2))
        return 0
    for name in ("binary", "model", "llama_cli", "output"):
        if getattr(args, name) is None:
            parser.error("--" + name.replace("_", "-") + " is required")
        setattr(args, name, getattr(args, name).resolve())
    for path in (args.binary, args.model, args.llama_cli):
        if not path.is_file():
            parser.error("missing input: " + str(path))
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("output directory must be new or empty")
    args.output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.tasks, args.output / "predeclared_tasks.json")
    shutil.copyfile(entrypoint, args.output / "runner_snapshot.py")
    if controller != entrypoint:
        shutil.copyfile(controller, args.output / "controller_snapshot.py")
    shutil.copyfile(Path(base.__file__), args.output / "grading_helper_snapshot.py")
    manifest = {
        "schema_version": 1, "suite_id": fixture["suite_id"], "frozen_at": utc_now(),
        "fixture_sha256": base.sha256(args.tasks), "runner_sha256": base.sha256(entrypoint),
        "controller_sha256": base.sha256(controller),
        "grading_helper_sha256": base.sha256(Path(base.__file__)), "binary_sha256": base.sha256(args.binary),
        "model_sha256": base.sha256(args.model), "llama_cli_sha256": base.sha256(args.llama_cli),
        "binary_path": str(args.binary), "model_path": str(args.model), "llama_cli_path": str(args.llama_cli),
        "cli_description": args.cli_description, "python_version": sys.version,
        "policies": POLICIES, "initial_cap": INITIAL_CAP, "repair_cap": REPAIR_CAP,
        "direct_control_cap": CONTROL_CAP, "temperature": 0, "context_size": 4096,
        "candidate_envelope": args.candidate_envelope,
        "protocol_label": protocol_label or ("post-discovery same-task diagnostic" if args.candidate_envelope == "code-fence"
                                             else "original marker-envelope protocol"),
        "generation_timeout_seconds": args.generation_timeout, "test_timeout_seconds": args.test_timeout,
        "reference_validation": validation, "actual_token_count": None,
        "order": [{"task": task["id"], "control_first": index % 2 == 0,
                   "repair_order": ["self_review", "execution_feedback"] if index % 2 == 0 else
                                   ["execution_feedback", "self_review"]}
                  for index, task in enumerate(fixture["tasks"])],
        "selection_policy": "Both repair policies retain the shared initial code iff all public checks pass. Otherwise each makes exactly one repair call and retains that repair, even if its public checks fail. No hidden-check result affects generation or selection.",
        "diagnostic_policy": "At most the first three failing public-check diagnostics in fixture order, each truncated to 160 characters. Generic review knows public checks failed but receives no individual outcomes.",
        "interpretation": [
            f"{len(fixture['tasks'])} custom tasks; not a standardized or representative benchmark. Reuse status is stated in protocol_label.",
            "This controller uses real LlamaCppRuntime directly, not TeamOrchestrator, Pi, or Codex execution.",
            "Initial and direct1024 prompts are identical. Repair prompts differ only in their feedback section.",
            "Public examples are visible in every contract; hidden checks and references are never model inputs.",
            "Hidden grading starts only after every model call and candidate selection has completed.",
            "The initial response is physically shared; policy call/time totals charge it separately to each policy.",
            "Ceilings are not actual token parity; the runtime exposes neither usage nor finish reason.",
            "All calls run serially with fresh temporary storage. Latency includes CLI/model process startup.",
            "Outputs are stored verbatim from the runtime API; only strict code-envelope extraction is used, with no prose finalizer or code rewrite.",
            "Test children have timeout, minimal environment and POSIX resource limits; these are not a security sandbox.",
        ],
    }
    base.write_json(args.output / "manifest.json", manifest)
    attempts, decisions = {}, []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cognos-feedback-storage-") as temporary:
        storage = Path(temporary)
        for index, task in enumerate(fixture["tasks"]):
            contract = task_contract(fixture, task)
            initial_prompt = contract + "\n"
            if index % 2 == 0:
                control = run_generation(args, task, "direct1024", initial_prompt, CONTROL_CAP, storage)
                attempts[control["id"]] = control
            initial = run_generation(args, task, "initial512", initial_prompt, INITIAL_CAP, storage)
            attempts[initial["id"]] = initial
            selected = {"initial512": initial["id"]}
            provenance = {"initial512": [initial["id"]]}
            initial_directory = Path(initial["directory"])
            code_path = initial_directory / "candidate.py"
            current = (code_path if code_path.exists() else initial_directory / "answer.txt").read_text(encoding="utf-8")
            repair_order = manifest["order"][index]["repair_order"]
            for policy in repair_order:
                if initial["public_pass"]:
                    selected[policy] = initial["id"]
                    provenance[policy] = [initial["id"]]
                else:
                    feedback = public_diagnostics(initial) if policy == "execution_feedback" else None
                    prompt = repair_prompt(contract, current, feedback, args.candidate_envelope)
                    repaired = run_generation(args, task, policy, prompt, REPAIR_CAP, storage)
                    repaired["input_candidate_sha256"] = digest_text(current)
                    repaired["public_feedback"] = feedback
                    base.write_json(Path(repaired["directory"]) / "attempt.json", repaired)
                    attempts[repaired["id"]] = repaired
                    selected[policy] = repaired["id"]
                    provenance[policy] = [initial["id"], repaired["id"]]
            if index % 2 != 0:
                control = run_generation(args, task, "direct1024", initial_prompt, CONTROL_CAP, storage)
                attempts[control["id"]] = control
            selected["direct1024"] = control["id"]
            provenance["direct1024"] = [control["id"]]
            decisions.append({"task_id": task["id"], "initial_public_pass": initial["public_pass"],
                              "selected": selected, "policy_attempts": provenance})
            base.write_json(args.output / "selection_progress.json", decisions)
    frozen_selections = {"frozen_at": utc_now(), "hidden_grading_started": False, "decisions": decisions}
    base.write_json(args.output / "selections_before_hidden_grading.json", frozen_selections)
    print("All model calls and selections complete; beginning hidden grading.", flush=True)
    task_lookup = {task["id"]: task for task in fixture["tasks"]}
    for attempt in attempts.values():
        attempt["hidden"] = grade(attempt, task_lookup[attempt["task_id"]], "hidden_tests", args.test_timeout)
        base.write_json(Path(attempt["directory"]) / "attempt.json", attempt)
    rows = []
    for decision in decisions:
        for policy in POLICIES:
            attempt = attempts[decision["selected"][policy]]
            charged = [attempts[identifier] for identifier in decision["policy_attempts"][policy]]
            public, hidden = attempt["public"], attempt["hidden"]
            rows.append({"task_id": decision["task_id"], "policy": policy,
                         "selected_attempt": attempt["id"], "policy_attempts": [item["id"] for item in charged],
                         "repair_performed": policy in ("self_review", "execution_feedback") and len(charged) == 2,
                         "generation_ok": attempt["generation_ok"], "public_pass": public["all_passed"],
                         "hidden_pass": hidden["all_passed"],
                         "full_pass": public["all_passed"] and hidden["all_passed"] and attempt["generation_ok"],
                         "public_groups_passed": public["assertion_groups_passed"],
                         "hidden_groups_passed": hidden["assertion_groups_passed"],
                         "public_groups_total": public["assertion_groups_total"],
                         "hidden_groups_total": hidden["assertion_groups_total"],
                         "policy_calls_started": sum(item["runtime_calls_started"] for item in charged),
                         "policy_declared_token_ceiling": sum(item["sum_declared_max_tokens"] for item in charged),
                         "policy_generation_wall_seconds": sum(item["generation_process"]["elapsed_seconds"] for item in charged)})
    report = {"manifest": manifest, "finished_at": utc_now(), "summary": policy_summary(rows),
              "physical_execution": {"attempts": len(attempts),
                  "model_calls_started": sum(item["runtime_calls_started"] for item in attempts.values()),
                  "sum_declared_max_tokens": sum(item["sum_declared_max_tokens"] for item in attempts.values()),
                  "generation_wall_seconds": sum(item["generation_process"]["elapsed_seconds"] for item in attempts.values()),
                  "experiment_wall_seconds": time.monotonic() - started, "actual_token_count": None},
              "inputs_unchanged": {"fixture": base.sha256(args.tasks) == manifest["fixture_sha256"],
                  "runner": base.sha256(entrypoint) == manifest["runner_sha256"],
                  "controller": base.sha256(controller) == manifest["controller_sha256"],
                  "grading_helper": base.sha256(Path(base.__file__)) == manifest["grading_helper_sha256"],
                  "binary": base.sha256(args.binary) == manifest["binary_sha256"]},
              "results": rows, "attempts": list(attempts.values())}
    base.write_json(args.output / "report.json", report)
    checksums = {str(path.relative_to(args.output)): base.sha256(path)
                 for path in sorted(args.output.rglob("*")) if path.is_file()}
    base.write_json(args.output / "artifact_sha256.json", checksums)
    print(json.dumps({"summary": report["summary"], "physical_execution": report["physical_execution"],
                      "inputs_unchanged": report["inputs_unchanged"]}, indent=2), flush=True)
    return 0 if all(report["inputs_unchanged"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

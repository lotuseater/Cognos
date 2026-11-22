#!/usr/bin/env python3
"""Small predeclared coding experiment using the real Cognos C++ harness.

Example:
  python tools/coding_benchmark.py --binary build/cognos_coding_benchmark \
      --model /absolute/model.gguf --llama-cli /absolute/seeded-llama-cli \
      --output /absolute/new-results-directory

The default arms are direct (192 tokens), temperature-normalized Cognos with
native role ceilings, and direct-budget (692 tokens). 692 is the sum of the
ordinary draft/review/final/final-review ceilings, not equal measured compute.
No assertion or reference solution is included in any generation prompt.
Candidate execution has time/resource limits; it is not a security sandbox.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TASKS = REPO_ROOT / "tests" / "fixtures" / "coding_tasks.json"


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_process(command: list[str], cwd: Path, env: dict[str, str], timeout: float,
                stdout_path: Path, stderr_path: Path) -> dict:
    started = time.monotonic()
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=stdout, stderr=stderr,
                                   start_new_session=os.name == "posix")
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            # popen in the C++ runtime adds a shell and a llama-cli descendant.
            # Killing only the C++ parent would leave inference running.
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif timed_out:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               check=False, timeout=15)
                process.kill()
            process.wait()
    return {"returncode": process.returncode, "timed_out": timed_out,
            "elapsed_seconds": time.monotonic() - started}


def minimal_test_env() -> dict[str, str]:
    # The child uses -I (and therefore -E); no interpreter hash seed is claimed.
    env = {"PATH": os.defpath, "PYTHONIOENCODING": "utf-8"}
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def set_test_limits(cpu_seconds: float) -> bool:
    if os.name != "posix":
        return False
    import resource
    limits = [(resource.RLIMIT_CPU, max(1, math.ceil(cpu_seconds))),
              (resource.RLIMIT_AS, 384 * 1024 * 1024),
              (resource.RLIMIT_FSIZE, 1024 * 1024),
              (resource.RLIMIT_NOFILE, 32), (resource.RLIMIT_CORE, 0)]
    for kind, wanted in limits:
        _, hard = resource.getrlimit(kind)
        value = wanted if hard == resource.RLIM_INFINITY else min(wanted, hard)
        resource.setrlimit(kind, (value, value))
    return True


def test_child(request_path: Path, result_path: Path) -> int:
    request = json.loads(request_path.read_text(encoding="utf-8"))
    limited = set_test_limits(request["cpu_seconds"])
    code = compile(request["code"], "<candidate>", "exec")
    results = []
    for test in request["tests"]:
        started = time.monotonic()
        try:
            namespace = {"__name__": "candidate"}
            exec(code, namespace)
            if not callable(namespace.get(request["function"])):
                raise AssertionError("required function is not callable")
            exec(compile(test["code"], "<held-out-test>", "exec"), namespace)
            result = {"label": test["label"], "passed": True}
        except BaseException as error:
            result = {"label": test["label"], "passed": False,
                      "error": type(error).__name__ + ": " + str(error)[:500]}
        result["elapsed_seconds"] = time.monotonic() - started
        results.append(result)
        # Preserve completed assertion groups if a later case hangs.
        write_json(result_path, {"tests": results, "resource_limits_applied": limited})
    return 0


def extract_code(answer: str, function: str) -> tuple[str, str]:
    # Identical deterministic extraction for every arm. No repair, substring
    # search for a good solution, execution feedback, or choice among candidates.
    code = answer.strip()
    envelope = "bare"
    if code.startswith("FINAL:"):
        code = code[len("FINAL:"):].lstrip(" \t\r\n")
        envelope = "final_prefix"
    if code.startswith("```"):
        match = re.fullmatch(r"```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```[ \t]*",
                             code, flags=re.DOTALL | re.IGNORECASE)
        if match is None:
            raise ValueError("answer is not one complete Python code block")
        code = match.group(1)
        envelope += "+fence"
    tree = ast.parse(code, filename="<candidate>")
    if not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and
               node.name == function for node in tree.body):
        raise ValueError("required top-level function definition is missing")
    return code + "\n", envelope


def grade_code(code: str, task: dict, directory: Path, timeout: float) -> dict:
    with tempfile.TemporaryDirectory(prefix="cognos-python-test-") as temporary:
        cwd = Path(temporary)
        request_path, result_path = cwd / "request.json", cwd / "result.json"
        write_json(request_path, {"code": code, "function": task["function"],
                                  "tests": task["tests"], "cpu_seconds": timeout})
        process = run_process([sys.executable, "-I", "-S", str(Path(__file__).resolve()),
                               "--_test-child", str(request_path), str(result_path)],
                              cwd, minimal_test_env(), timeout,
                              directory / "tests.stdout.txt", directory / "tests.stderr.txt")
        try:
            report = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = {"tests": [], "resource_limits_applied": False}
        completed = {test["label"]: test for test in report["tests"]}
        results = [completed.get(test["label"], {
            "label": test["label"], "passed": False,
            "error": "test process timeout" if process["timed_out"] else "test process ended early"
        }) for test in task["tests"]]
        return {"tests": results, "assertion_groups_passed": sum(t["passed"] for t in results),
                "assertion_groups_total": len(results),
                "all_passed": all(t["passed"] for t in results) and
                              process["returncode"] == 0 and not process["timed_out"],
                "resource_limits_applied": report["resource_limits_applied"],
                "process": process}


def load_fixture(path: Path) -> dict:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    if fixture.get("schema_version") != 1 or not fixture.get("tasks"):
        raise ValueError("unsupported or empty task fixture")
    identifiers = [task["id"] for task in fixture["tasks"]]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("duplicate task identifiers")
    for task in fixture["tasks"]:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", task["id"]):
            raise ValueError("unsafe task identifier")
        labels = [test["label"] for test in task["tests"]]
        if not labels or len(set(labels)) != len(labels):
            raise ValueError("missing or duplicate assertion labels")
        compile(task["reference_solution"], "<reference>", "exec")
        for test in task["tests"]:
            compile(test["code"], "<held-out-test>", "exec")
    return fixture


def collect_journal(path: Path) -> list[dict]:
    events = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass  # A killed process may leave its last event incomplete.
    return events


def run_case(args: argparse.Namespace, fixture: dict, task: dict, arm: str,
             directory: Path, storage_root: Path) -> dict:
    directory.mkdir()
    prompt = task["prompt"] + "\n\n" + fixture["generation_instruction"] + "\n"
    prompt_path, result_path = directory / "prompt.txt", directory / "runtime.json"
    prompt_path.write_text(prompt, encoding="utf-8")
    env = os.environ.copy()
    env.pop("COGNOS_EVAL_MODE", None)
    env.pop("COGNOS_ACTIVE_ADAPTER", None)
    env.update(COGNOS_REPO_ROOT=str(REPO_ROOT), COGNOS_STORAGE_ROOT=str(storage_root),
               COGNOS_LOCAL_MODEL=str(args.model), COGNOS_LLAMA_CLI=str(args.llama_cli))
    command = [str(args.binary), "--arm", arm, "--prompt-file", str(prompt_path),
               "--output", str(result_path)]
    process = run_process(command, REPO_ROOT, env, args.task_timeout,
                          directory / "generation.stdout.txt", directory / "generation.stderr.txt")
    row = {"task_id": task["id"], "arm": arm, "functional_pass": False,
           "assertion_groups_passed": 0, "assertion_groups_total": len(task["tests"]),
           "generation_process": process, "runtime_call_count": 0,
           "sum_declared_max_tokens": 0, "actual_token_count": None,
           "result_directory": str(directory)}
    journal = collect_journal(Path(str(result_path) + ".calls.jsonl"))
    starts = [event for event in journal if event.get("event") == "start"]
    row["runtime_call_count"] = len(starts)
    row["sum_declared_max_tokens"] = sum(event["effective_options"]["max_tokens"] for event in starts)
    trace = storage_root / "data" / "mission_traces.jsonl"
    if trace.exists():
        shutil.copyfile(trace, directory / "mission_traces.jsonl")
    if process["timed_out"]:
        row["status"] = "generation_timeout"
        return row
    if process["returncode"] != 0:
        row["status"] = "generation_process_error"
        return row
    try:
        raw = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        row.update(status="invalid_runtime_result", error=str(error))
        return row
    row.update(runtime_call_count=raw["runtime_call_count"],
               sum_declared_max_tokens=raw["sum_declared_max_tokens"],
               generation_ok=raw["generation_ok"], mission=raw["mission"])
    answer = raw["answer"]
    (directory / "answer.txt").write_text(answer, encoding="utf-8")
    if raw["runtime_call_count"] == 0:
        row["status"] = "no_model_call"
        return row
    if not answer.strip():
        row["status"] = "empty_answer"
        return row
    try:
        code, extraction = extract_code(answer, task["function"])
    except (SyntaxError, ValueError) as error:
        row.update(status="invalid_code", error=str(error))
        return row
    (directory / "candidate.py").write_text(code, encoding="utf-8")
    row["extraction"] = extraction
    test_report = grade_code(code, task, directory, args.test_timeout)
    write_json(directory / "tests.json", test_report)
    row.update(functional_pass=test_report["all_passed"],
               assertion_groups_passed=test_report["assertion_groups_passed"],
               status="passed" if test_report["all_passed"] else "functional_failure")
    # A failed intermediate review call and final functional correctness remain
    # separate observations. Neither is silently converted into the other.
    return row


def summarize(rows: list[dict], arms: list[str]) -> dict:
    summary = {}
    for arm in arms:
        selected = [row for row in rows if row["arm"] == arm]
        summary[arm] = {
            "tasks_total": len(selected),
            "tasks_passed": sum(row["functional_pass"] for row in selected),
            "assertion_groups_total": sum(row["assertion_groups_total"] for row in selected),
            "assertion_groups_passed": sum(row["assertion_groups_passed"] for row in selected),
            "runtime_calls_started": sum(row["runtime_call_count"] for row in selected),
            "sum_declared_max_tokens": sum(row["sum_declared_max_tokens"] for row in selected),
            "generation_wall_seconds": sum(row["generation_process"]["elapsed_seconds"] for row in selected),
            "generation_timeouts": sum(row["status"] == "generation_timeout" for row in selected),
            "actual_token_count": None,
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--llama-cli", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--arms", nargs="+", choices=["direct", "native", "direct-budget"],
                        default=["direct", "native", "direct-budget"])
    parser.add_argument("--task-timeout", type=float, default=600)
    parser.add_argument("--test-timeout", type=float, default=3)
    parser.add_argument("--cli-description", default="No seed or hardware override claimed by driver")
    parser.add_argument("--validate-fixtures", action="store_true")
    args = parser.parse_args()
    if args.task_timeout <= 0 or args.test_timeout <= 0:
        parser.error("timeouts must be positive")
    if len(args.arms) != len(set(args.arms)):
        parser.error("arms must be distinct")
    fixture = load_fixture(args.tasks)
    if args.validate_fixtures:
        with tempfile.TemporaryDirectory(prefix="cognos-fixture-check-") as temporary:
            total = 0
            for task in fixture["tasks"]:
                report = grade_code(task["reference_solution"], task, Path(temporary), args.test_timeout)
                if not report["all_passed"]:
                    print(json.dumps({"task": task["id"], "report": report}, indent=2))
                    return 1
                total += report["assertion_groups_passed"]
        print(json.dumps({"reference_tasks_passed": len(fixture["tasks"]),
                          "assertion_groups_passed": total, "model_calls": 0}))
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
    manifest = {
        "schema_version": 1, "suite_id": fixture["suite_id"],
        "tasks": [task["id"] for task in fixture["tasks"]], "arms": args.arms,
        "fixture_sha256": sha256(args.tasks), "binary_sha256": sha256(args.binary),
        "model_sha256": sha256(args.model), "llama_cli_sha256": sha256(args.llama_cli),
        "model_path": str(args.model), "llama_cli_path": str(args.llama_cli),
        "cli_description": args.cli_description, "python_version": sys.version,
        "task_timeout_seconds": args.task_timeout, "test_timeout_seconds": args.test_timeout,
        "temperature": 0, "context_size": 4096,
        "direct_max_tokens": 192, "direct_budget_max_tokens": 692,
        "native_role_max_tokens": {"draft": 220, "review": 140, "final": 192, "final_review": 140},
        "interpretation": [
            "Custom eight-task functional smoke experiment; not a standardized coding benchmark.",
            "Native means temperature-normalized Cognos; its token ceilings and orchestration are preserved.",
            "Arms do not have equal total compute. 692 is a nominal one-cycle ceiling, not actual token parity.",
            "Runtime has no generated-token usage or finish reason; declared ceilings are recorded separately.",
            "Each runtime chat reloads llama-cli; generation latency includes process/model startup.",
            "Fresh process, KnowledgeBase and external temporary storage per task/arm; no corpus or adapter.",
            "Held-out assertions and reference solutions are not supplied to generation; no test feedback is used.",
            "Candidate children use minimal environment, timeout and POSIX resource limits; not a security sandbox.",
        ],
    }
    write_json(args.output / "manifest.json", manifest)
    rows = []
    with tempfile.TemporaryDirectory(prefix="cognos-benchmark-storage-") as temporary:
        storage_base = Path(temporary)
        for index, task in enumerate(fixture["tasks"]):
            # Counterbalance model/page-cache order without random test selection.
            order = args.arms[index % len(args.arms):] + args.arms[:index % len(args.arms)]
            for arm in order:
                directory = args.output / (task["id"] + "__" + arm)
                row = run_case(args, fixture, task, arm, directory, storage_base / directory.name)
                rows.append(row)
                write_json(directory / "score.json", row)
                report = {"manifest": manifest, "summary": summarize(rows, args.arms), "results": rows}
                write_json(args.output / "report.json", report)
                print(json.dumps({"task": task["id"], "arm": arm, "status": row["status"],
                                  "calls": row["runtime_call_count"],
                                  "passed_groups": row["assertion_groups_passed"]}), flush=True)
    print(json.dumps(summarize(rows, args.arms), indent=2))
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--_test-child":
        raise SystemExit(test_child(Path(sys.argv[2]), Path(sys.argv[3])))
    raise SystemExit(main())

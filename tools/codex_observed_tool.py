#!/usr/bin/env python3
"""Record observable coding-tool work; this is NOT a Codex billing-token meter.

Run with the pinned metrics venv (tiktoken0.12.0). Supply one JSON object on stdin.
Kinds: start, read, search, edit, test, diagnostic, navigation, finish.
Ordinary operations carry a command list, executed without a shell. A navigation
operation may instead carry an actual external tool request/response and elapsed
seconds. Every result saves exact returned text, raw stdout/stderr, UTC/monotonic
time, observable-text token counts, and a hash-chained journal entry.

The encoding is o200k_base for a consistent text-volume proxy. It is not asserted
to be the hidden model's tokenizer or to include internal reasoning, system/tool
definitions, repeated context processing, provider framing, or billing usage.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import signal
import sys
import time

import tiktoken


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def bounded(text: str, limit: int, raw_path: Path) -> str:
    if len(text) <= limit:
        return text
    tail = min(4000, limit // 4)
    return (text[:limit-tail] + "\n[OUTPUT TRUNCATED; complete text: " + str(raw_path)
            + "]\n" + text[-tail:])


def source_hashes(project: Path) -> dict[str, str]:
    metadata = project / "_benchmark/TASK_METADATA.json"
    task = json.loads(metadata.read_text()) if metadata.exists() else {}
    allowed = set(task.get("editable_files", task.get("allowed_files", [])))
    hashes = {rel: sha((project / rel).read_bytes()) for rel in sorted(allowed)
              if (project / rel).is_file()}
    suffixes = {".py", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".js", ".mjs", ".ts", ".json"}
    for parent in {Path(rel).parent for rel in allowed}:
        for path in (project / parent).glob("*"):
            if path.is_file() and path.suffix.lower() in suffixes:
                hashes.setdefault(path.relative_to(project).as_posix(), sha(path.read_bytes()))
    return hashes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--log-dir", required=True, type=Path)
    parser.add_argument("--max-operations", type=int, default=20)
    parser.add_argument("--max-seconds", type=float, default=360)
    parser.add_argument("--return-chars", type=int, default=24000)
    args = parser.parse_args()
    project, logdir = args.project.resolve(), args.log_dir.resolve()
    if not project.is_dir() or args.return_chars < 1000:
        parser.error("Existing project and at least1000 returned characters required")
    raw_request = sys.stdin.read()
    request = json.loads(raw_request)
    kind = request.get("kind")
    permitted = {"start", "read", "search", "edit", "test", "diagnostic", "navigation", "finish"}
    if kind not in permitted:
        parser.error("Unknown operation kind")
    logdir.mkdir(parents=True, exist_ok=True)
    lock = (logdir / "recorder.lock").open("a")
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    state_path = logdir / "state.json"
    if kind == "start":
        if state_path.exists():
            parser.error("A task may only start once")
        state = {"task_id": request["task_id"], "condition": request["condition"],
                 "project": str(project), "started_at_utc": utc(), "started_monotonic": time.monotonic(),
                 "operation_count": 0, "public_check_count": 0, "records": 0,
                 "previous_record_sha256": None, "finished": False}
    elif not state_path.exists():
        parser.error("Start the task before using coding tools")
    else:
        state = json.loads(state_path.read_text())
    if state["project"] != str(project) or state.get("finished"):
        parser.error("Wrong project or task already frozen")

    enc = tiktoken.get_encoding("o200k_base")
    validation_error, command, cwd, requested_timeout = None, None, project, 90.0
    if kind not in {"start", "finish"}:
        if "external_response" in request:
            if kind != "navigation" or "tool_name" not in request or "arguments" not in request:
                validation_error = "External responses require named navigation tool and arguments"
        else:
            command = request.get("command")
            if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
                validation_error = "Command must be a nonempty list of strings"
            try:
                cwd = (project / request.get("cwd", ".")).resolve()
                requested_timeout = float(request.get("timeout", 90))
                if not cwd.is_relative_to(project) or not math.isfinite(requested_timeout) or requested_timeout <= 0:
                    validation_error = "Invalid working directory or nonpositive timeout"
            except (TypeError, ValueError):
                validation_error = "Invalid working-directory/timeout type"
    sequence = state["records"] + 1
    directory = logdir / ("operation_%03d" % sequence)
    directory.mkdir()
    (directory / "request.json").write_text(raw_request)
    started, started_utc = time.monotonic(), utc()
    elapsed_at_start = started - state["started_monotonic"]
    substantive = kind not in {"start", "finish"}
    is_public = kind == "test" and request.get("controlling_public_check", False)
    public_source_before = source_hashes(project) if is_public else None
    rejected = None
    if substantive and state["operation_count"] >= args.max_operations:
        rejected = "substantive_operation_limit"
    elif substantive and elapsed_at_start >= args.max_seconds:
        rejected = "task_elapsed_time_limit"
    elif is_public and state["public_check_count"] >= 3:
        rejected = "public_check_invocation_limit"

    stdout, stderr, returncode, timed_out = "", "", 0, False
    original_stdout, original_stderr = None, None
    external_display_policy = None
    if rejected:
        stdout, returncode = "Operation rejected: " + rejected, 2
    elif validation_error:
        stdout, returncode = "Invalid operation: " + validation_error, 2
    elif kind == "start":
        stdout = "Started " + state["task_id"] + "; recorder is active."
    elif kind == "finish":
        hashes = source_hashes(project)
        state.update(finished=True, finished_at_utc=utc(), final_source_hashes=hashes,
                     final_elapsed_seconds=time.monotonic()-state["started_monotonic"],
                     solver_completion_note=request.get("completion_note", ""))
        stdout = "Frozen " + state["task_id"] + "; final source hashes recorded."
    elif "external_response" in request:
        response = request["external_response"]
        blocks = response.get("content", []) if isinstance(response, dict) else []
        texts = [item["text"] for item in blocks
                 if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)]
        if texts:
            stdout = "\n".join(texts)
            external_display_policy = "MCP text content, without duplicate structured-content rendering"
        else:
            stdout = json.dumps(response, ensure_ascii=False, indent=2)
            external_display_policy = "JSON fallback because no MCP text content exists"
        write_json(directory / "external_response.json", response)
    else:
        timeout = min(requested_timeout, max(0.1, args.max_seconds-elapsed_at_start))
        try:
            proc = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True)
            try:
                original_stdout, original_stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                original_stdout, original_stderr = proc.communicate()
                timed_out = True
            stdout = original_stdout.decode("utf-8", errors="replace")
            stderr = original_stderr.decode("utf-8", errors="replace")
            returncode = proc.returncode
        except (OSError, ValueError) as exc:
            stderr, returncode = str(exc), 127

    if substantive and not rejected:
        state["operation_count"] += 1
        if is_public:
            state["public_check_count"] += 1
    (directory / "stdout.txt").write_text(stdout)
    (directory / "stderr.txt").write_text(stderr)
    if original_stdout is not None:
        (directory / "stdout.bytes").write_bytes(original_stdout)
        (directory / "stderr.bytes").write_bytes(original_stderr)
    raw_output = stdout + ("\n[stderr]\n" + stderr if stderr else "")
    (directory / "raw_output.txt").write_text(raw_output)
    returned = ("[operation %d; kind=%s; exit=%s; timeout=%s]\n" %
                (sequence, kind, returncode, timed_out)) + bounded(raw_output, args.return_chars, directory/"raw_output.txt")
    (directory / "returned_text.txt").write_text(returned)
    public_result = None
    if is_public and not rejected and not validation_error:
        try:
            parsed = json.loads(stdout)
            if isinstance(parsed, dict) and "fully_passing" in parsed:
                public_result = {key: parsed[key] for key in ("fully_passing", "groups_passed", "groups_total") if key in parsed}
        except ValueError:
            pass
    # Do not misclassify received remote output as text generated by the solver.
    request_for_count = dict(request)
    request_for_count.pop("external_response", None)
    request_text = json.dumps(request_for_count, ensure_ascii=False, separators=(",", ":"))
    record = {
        "sequence": sequence, "kind": kind, "purpose": request.get("purpose"),
        "started_at_utc": started_utc, "finished_at_utc": utc(),
        "elapsed_at_start_seconds": elapsed_at_start,
        "operation_wall_seconds": time.monotonic()-started,
        "external_tool_wall_seconds": request.get("external_elapsed_seconds"),
        "external_display_policy": external_display_policy,
        "substantive": substantive, "rejected": rejected, "returncode": returncode,
        "validation_error": validation_error,
        "timed_out": timed_out, "controlling_public_check": is_public,
        "public_result": public_result,
        "source_hashes_at_public_check": public_source_before,
        "source_unchanged_during_public_check": public_source_before == source_hashes(project) if is_public else None,
        "request_sha256": sha(raw_request.encode()), "returned_text_sha256": sha(returned.encode()),
        "raw_output_sha256": sha(raw_output.encode()),
        "raw_output_scope": "UTF-8 decoded text with replacement; original subprocess byte streams saved separately",
        "stdout_bytes_sha256": sha(original_stdout) if original_stdout is not None else None,
        "stderr_bytes_sha256": sha(original_stderr) if original_stderr is not None else None,
        "request_text_tokens_o200k": len(enc.encode(request_text, disallowed_special=())),
        "returned_text_tokens_o200k": len(enc.encode(returned, disallowed_special=())),
        "raw_output_characters": len(raw_output), "returned_text_characters": len(returned),
        "returned_output_truncated": len(raw_output) > args.return_chars,
        "encoding": "o200k_base", "tiktoken_version": tiktoken.__version__,
        "measurement_scope": "Observable task-tool text volume only; not total model input/output usage",
        "model_input_tokens": None, "model_output_tokens": None, "reasoning_tokens": None,
        "previous_record_sha256": state["previous_record_sha256"],
    }
    record_bytes = (json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n").encode()
    (directory / "record.json").write_bytes(record_bytes)
    state.update(records=sequence, previous_record_sha256=sha(record_bytes))
    write_json(state_path, state)
    with (logdir / "journal.jsonl").open("a") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    if kind == "finish" and state["finished"]:
        journal = [json.loads(line) for line in (logdir / "journal.jsonl").read_text().splitlines()]
        public_checks = [row for row in journal if row["controlling_public_check"]]
        last = public_checks[-1] if public_checks else None
        bound = bool(last and (last.get("public_result") or {}).get("fully_passing")
                     and last["source_unchanged_during_public_check"]
                     and last["source_hashes_at_public_check"] == state["final_source_hashes"])
        receipt = {"task_id": state["task_id"], "workflow": state["condition"],
                   "utc_start": state["started_at_utc"], "utc_end": state["finished_at_utc"],
                   "elapsed_seconds": state["final_elapsed_seconds"], "operation_count": state["operation_count"],
                   "public_check_count": state["public_check_count"], "operation_log": journal,
                   "final_source_hashes": state["final_source_hashes"], "final_public_check_matches_source": bound,
                   "frozen": True, "completion_note": state["solver_completion_note"],
                   "model_input_tokens": None, "model_output_tokens": None,
                   "token_scope": "o200k_base observable text-volume proxy only", "recorder_log_dir": str(logdir)}
        work = project / "_benchmark/work"
        work.mkdir(parents=True, exist_ok=True)
        write_json(work / "receipt.json", receipt)
    sys.stdout.write(returned)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

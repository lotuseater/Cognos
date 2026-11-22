#!/usr/bin/env python3
"""Record multistep study requests, evidence and elapsed time without native usage.

Run with tiktoken==0.12.0 and send one UTF-8 JSON object on stdin. Every request
is retained verbatim. The PRIMARY metric encodes sorted, compact JSON of that
request with only the top-level ``external_response`` removed. Thus commands,
code, purposes, notes, start text and the entire finish ``final_report`` count
once; received tool/stdout text and files produced by those commands do not.
Host JS/CLI wrapper syntax, the final fixed chat acknowledgment, hidden reasoning,
replayed context, provider framing and native/billing usage are outside scope.

Kinds: start, read, search, edit, test, diagnostic, navigation, note, finish.
Ordinary operations execute argv without an implicit shell. External navigation
can carry tool_name, arguments, external_response and external_elapsed_seconds.
A note carries text; finish carries the COMPLETE final_report. All substantive
agent text belongs in these requests; this executable cannot observe unrecorded
chat or enforce that protocol. It grants no filesystem or execution permission.

Metadata at _benchmark/TASK_METADATA.json supplies editable_files,
allowed_new_helper_dirs, protected_public_paths and an exact public_check_command.
Only that command from the project root can be a controlling public check.
Budgets and metadata are frozen at start. Finish remains available after a budget
is exhausted so failure and the full final report can still be recorded.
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
import re
import signal
import subprocess
import sys
import time

import tiktoken


SCHEMA_VERSION = 1
ENCODING = "o200k_base"
TIKTOKEN_VERSION = "0.12.0"
KINDS = {"start", "read", "search", "edit", "test", "diagnostic", "navigation", "note", "finish"}
SOURCE_SUFFIXES = {".py", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json", ".rs", ".go"}
NATIVE_FIELDS = ("model_input_tokens", "model_output_tokens", "reasoning_tokens")
AUTHOR_SCOPE = ("Recorded model-authored request payload text only: UTF-8 sorted compact JSON, "
                "excluding top-level external_response; tiktoken0.12.0/o200k_base. Includes start, "
                "commands/code, notes/ledgers and full finish report once. Excludes received tool "
                "output, generated files counted again, host JS/CLI wrappers, final fixed chat "
                "acknowledgment, hidden reasoning, native/billing usage and unrecorded conversation.")


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def parse_json(data: bytes):
    def bad_constant(value):
        raise ValueError("Non-finite JSON number: " + value)
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=bad_constant)


def write_json(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical(value) + b"\n")
    temporary.replace(path)


def safe_relative(value: str, allow_root=False) -> str:
    if not isinstance(value, str):
        raise ValueError("Path must be a string")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or (str(path) == "." and not allow_root):
        raise ValueError("Path must be relative and confined to the project: " + value)
    return path.as_posix()


def confined(project: Path, rel: str) -> Path:
    path = project / rel
    if not path.resolve().is_relative_to(project):
        raise ValueError("Path resolves outside project: " + rel)
    return path


def source_spec(metadata: dict) -> tuple[list[str], list[str]]:
    paths = metadata.get("editable_files", metadata.get("allowed_files", []))
    directories = metadata.get("allowed_new_helper_dirs", [])
    if not isinstance(paths, list) or not isinstance(directories, list):
        raise ValueError("Source paths and helper directories must be lists")
    return (sorted({safe_relative(p) for p in paths}),
            sorted({safe_relative(p, allow_root=True) for p in directories}))


def save_blob(logdir: Path | None, data: bytes) -> str:
    digest = sha(data)
    if logdir is not None:
        blobs = logdir / "blobs"
        blobs.mkdir(exist_ok=True)
        path = blobs / digest
        if path.exists():
            if sha(path.read_bytes()) != digest:
                raise ValueError("Existing evidence blob has changed: " + digest)
        else:
            path.write_bytes(data)
    return digest


def source_hashes(project: Path, source_paths: list[str] | None = None,
                  helper_dirs: list[str] | None = None,
                  logdir: Path | None = None) -> dict[str, str]:
    """Self-contained source binding; does not import or modify the old recorder.

    Explicit editable files and same-directory source siblings mirror the frozen
    recorder's scope. Explicit allowed_new_helper_dirs additionally recurse.
    Source bytes are evidence only and are NEVER added to authored-token totals.
    """
    project = project.resolve()
    if source_paths is None:
        meta_path = project / "_benchmark/TASK_METADATA.json"
        metadata = parse_json(meta_path.read_bytes()) if meta_path.exists() else {}
        source_paths, helper_dirs = source_spec(metadata)
    helper_dirs = helper_dirs or []
    candidates = {safe_relative(p) for p in source_paths}
    for parent in {Path(p).parent.as_posix() for p in source_paths}:
        directory = confined(project, parent)
        if directory.is_dir():
            candidates.update(p.relative_to(project).as_posix() for p in directory.iterdir()
                              if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES)
    for rel in helper_dirs:
        directory = confined(project, safe_relative(rel, allow_root=True))
        if directory.is_dir():
            candidates.update(p.relative_to(project).as_posix() for p in directory.rglob("*")
                              if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES)
    result = {}
    for rel in sorted(candidates):
        path = confined(project, rel)
        if path.is_file():
            result[rel] = save_blob(logdir, path.read_bytes())
    return result


def protected_hashes(project: Path, paths: list[str], logdir: Path | None = None) -> dict[str, str]:
    result = {}
    for rel in paths:
        path = confined(project, rel)
        children = sorted(path.rglob("*")) if path.is_dir() else [path]
        for child in children:
            if child.is_file():
                child_rel = child.relative_to(project).as_posix()
                result[child_rel] = save_blob(logdir, confined(project, child_rel).read_bytes())
    return dict(sorted(result.items()))


def work_artifact_hashes(project: Path, logdir: Path | None = None) -> dict[str, str]:
    """Bind authored note/ledger/result artifacts without counting them twice."""
    result = {}
    work = project / "_benchmark/work"
    if not work.is_dir():
        return result
    for path in sorted(work.rglob("*")):
        relative = path.relative_to(work)
        if (relative.as_posix() == "receipt.json" or any(part in {"__pycache__", ".pytest_cache"} for part in relative.parts)
                or path.suffix == ".pyc" or not path.is_file()):
            continue
        rel = path.relative_to(project).as_posix()
        result[rel] = save_blob(logdir, confined(project, rel).read_bytes())
    return result


def snapshot(project: Path, binding: dict, logdir: Path, protected=False):
    try:
        if protected:
            return protected_hashes(project, binding["protected_public_paths"], logdir), None
        return source_hashes(project, binding["source_paths"], binding["source_helper_dirs"], logdir), None
    except (OSError, ValueError) as exc:
        return {}, str(exc)


def external_display(response) -> tuple[str, str]:
    blocks = response.get("content", []) if isinstance(response, dict) else []
    if not isinstance(blocks, list):
        blocks = []
    texts = [item["text"] for item in blocks if isinstance(item, dict)
             and item.get("type") == "text" and isinstance(item.get("text"), str)]
    if texts:
        return "\n".join(texts), "MCP text blocks once; structured-content duplicate excluded"
    return json.dumps(response, ensure_ascii=False, indent=2, allow_nan=False), "JSON fallback: no MCP text blocks"


def graphify_display(response, scope: dict, tool_name: str) -> tuple[str, dict]:
    """Fail closed: display only allowed-path NODE blocks, never raw fallback.

    Full response bytes remain in audit artifacts. Preambles, relationship
    sections, unscoped metadata, and excluded-path blocks are not displayed.
    This is a study display boundary, not permission to query another repository.
    """
    info = {"policy": "Pinned Graphify query_graph NODE allowlist v1", "error": None,
            "repository_id": scope["repository_id"], "commit_sha": scope["commit_sha"],
            "grounded": None, "clipped": None, "included_nodes": 0, "omitted_nodes": 0,
            "displayed_paths": []}

    def fail(reason):
        info["error"] = reason
        return ("Graphify display filter error: " + reason +
                ". Use ordinary source reads/searches; raw response is controller audit evidence only."), info

    if not re.search(r"(?:^|[._])query_graph$", tool_name):
        return fail("only query_graph is supported")
    structured = response.get("structuredContent") if isinstance(response, dict) else None
    if not isinstance(structured, dict):
        return fail("missing structured query result")
    if structured.get("repositoryId") != scope["repository_id"]:
        return fail("repository binding mismatch")
    if structured.get("commitSha") != scope["commit_sha"]:
        return fail("commit binding mismatch")
    if structured.get("tool") != "query_graph":
        return fail("response is not query_graph")
    result = structured.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("context"), str):
        return fail("missing context")
    context = result["context"]
    info["grounded"] = result.get("grounded") if isinstance(result.get("grounded"), bool) else None
    info["clipped"] = result.get("clipped") if isinstance(result.get("clipped"), bool) else None
    boundaries = list(re.finditer(r"(?m)^(?:NODE |## )", context))
    headers = [match for match in boundaries if context.startswith("NODE ", match.start())]
    if not headers:
        return fail("no parseable NODE blocks")
    allowed = set(scope["allowed_paths"])
    kept, displayed_paths = [], set()
    for index, boundary in enumerate(boundaries):
        if not context.startswith("NODE ", boundary.start()):
            continue
        end = boundaries[index + 1].start() if index + 1 < len(boundaries) else len(context)
        block = context[boundary.start():end].rstrip()
        first = block.splitlines()[0]
        match = re.fullmatch(r"NODE .+ \[src=([^\s\]]+) loc=L[^\]\r\n]+\](?:\s+\(no def body\))?", first)
        if not match:
            return fail("unparseable NODE header")
        path = match.group(1)
        try:
            if safe_relative(path) != path:
                return fail("noncanonical NODE source path")
        except ValueError:
            return fail("unsafe NODE source path")
        if path not in allowed:
            info["omitted_nodes"] += 1
            continue
        if first.endswith("(no def body)"):
            block = first
        else:
            # The retrieved source block must have a complete fenced body.
            # Drop any prose/relationships after its closing fence.
            lines = block.splitlines()
            fences = [i for i, line in enumerate(lines) if line == "```"]
            if len(fences) != 2:
                return fail("incomplete or ambiguous NODE source body")
            if any(not line.startswith("  summary:") and line.strip()
                   for line in lines[1:fences[0]]):
                return fail("unexpected NODE preamble")
            block = "\n".join(lines[:fences[1]+1])
        kept.append(block)
        displayed_paths.add(path)
    info["included_nodes"] = len(kept)
    info["displayed_paths"] = sorted(displayed_paths)
    header = "[Graphify scope: " + canonical({k: info[k] for k in (
        "repository_id", "commit_sha", "grounded", "clipped", "included_nodes", "omitted_nodes")}).decode() + "]"
    return header + "\n" + ("\n\n".join(kept) if kept else "No allowed-path NODE blocks were returned; use ordinary source reads/searches."), info


def render_returned(sequence: int, kind: str, returncode: int, timed_out: bool,
                    raw: str, limit: int, raw_path: Path) -> tuple[str, bool]:
    header = f"[operation {sequence}; kind={kind}; exit={returncode}; timeout={timed_out}]\n"
    available = limit - len(header)
    if len(raw) <= available:
        return header + raw, False
    marker = "\n[OUTPUT TRUNCATED; complete text: " + str(raw_path) + "]\n"
    if len(marker) > available:
        marker = "\n[OUTPUT TRUNCATED; see raw_output.txt]\n"
    remainder = max(0, available - len(marker))
    tail = min(4000, remainder // 4)
    body = raw[:remainder-tail] + marker + (raw[-tail:] if tail else "")
    return header + body, True


def public_result(stdout: str):
    try:
        parsed = parse_json(stdout.encode("utf-8"))
        if isinstance(parsed, dict) and isinstance(parsed.get("fully_passing"), bool):
            return {key: parsed[key] for key in ("fully_passing", "groups_passed", "groups_total") if key in parsed}
    except (ValueError, UnicodeError):
        pass
    return None


def final_public_binding(journal: list[dict], final_sources: dict, final_protected: dict,
                         initial_protected: dict) -> tuple[bool, int | None]:
    executed = [r for r in journal if r["public_check_executed"]]
    last = executed[-1] if executed else None
    bound = bool(last and last["successful_public_check"]
                 and last["source_hashes_at_public_check"] == final_sources
                 and final_protected == initial_protected)
    return bound, last["sequence"] if last else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--log-dir", required=True, type=Path)
    parser.add_argument("--max-operations", type=int, default=40)
    parser.add_argument("--max-seconds", type=float, default=600)
    parser.add_argument("--max-public-checks", type=int, default=4)
    parser.add_argument("--return-chars", type=int, default=24000)
    args = parser.parse_args()
    project, logdir = args.project.resolve(), args.log_dir.resolve()
    if not project.is_dir() or args.return_chars < 1000:
        parser.error("An existing project and at least 1000 return characters are required")
    if args.max_operations < 0 or args.max_public_checks < 0 or not math.isfinite(args.max_seconds) or args.max_seconds <= 0:
        parser.error("Invalid operation/public-check/time budget")
    if tiktoken.__version__ != TIKTOKEN_VERSION:
        parser.error("The recorder requires tiktoken==" + TIKTOKEN_VERSION)
    try:
        raw_request = sys.stdin.buffer.read()
        request = parse_json(raw_request)
        if not isinstance(request, dict):
            raise ValueError("Request must be a JSON object")
        authored = dict(request)
        authored.pop("external_response", None)
        authored_bytes = canonical(authored)
    except (ValueError, UnicodeError) as exc:
        parser.error(str(exc))
    kind = request.get("kind")
    if not isinstance(kind, str):
        parser.error("kind must be a string")
    logdir.mkdir(parents=True, exist_ok=True)
    lock = (logdir / "recorder.lock").open("a")
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    started, started_utc = time.monotonic(), utc()
    state_path = logdir / "state.json"
    recorder_sha256 = sha(Path(__file__).read_bytes())
    invocation_limits = {"operations": args.max_operations, "seconds": args.max_seconds,
                         "public_checks": args.max_public_checks, "return_chars": args.return_chars}
    if kind == "start":
        if state_path.exists():
            parser.error("A task may only start once")
        if not all(isinstance(request.get(k), str) and request[k] for k in ("task_id", "condition")):
            parser.error("Start requires nonempty task_id and condition strings")
        try:
            metadata = parse_json((project / "_benchmark/TASK_METADATA.json").read_bytes())
            paths, directories = source_spec(metadata)
            protected = metadata.get("protected_public_paths", [])
            if not isinstance(protected, list):
                raise ValueError("protected_public_paths must be a list")
            protected = sorted({"_benchmark/TASK_METADATA.json", *(safe_relative(p) for p in protected)})
            for rel in protected:
                if not confined(project, rel).exists():
                    raise ValueError("Missing protected input: " + rel)
            checker = metadata.get("public_check_command")
            if checker is not None and (not isinstance(checker, list) or not checker
                    or not all(isinstance(x, str) for x in checker)):
                raise ValueError("public_check_command must be an argv list")
            graphify_scope = metadata.get("graphify_scope")
            if graphify_scope is not None:
                if (not isinstance(graphify_scope, dict)
                        or not all(isinstance(graphify_scope.get(k), str) and graphify_scope[k]
                                   for k in ("repository_id", "commit_sha"))
                        or not isinstance(graphify_scope.get("allowed_paths"), list)):
                    raise ValueError("Invalid graphify_scope metadata")
                graphify_scope = {"repository_id": graphify_scope["repository_id"],
                                  "commit_sha": graphify_scope["commit_sha"],
                                  "allowed_paths": sorted({safe_relative(p) for p in graphify_scope["allowed_paths"]})}
            binding = {"task_id": request["task_id"], "condition": request["condition"],
                       "project": str(project), "limits": invocation_limits,
                       "source_paths": paths, "source_helper_dirs": directories,
                       "protected_public_paths": protected, "public_check_command": checker,
                       "graphify_scope": graphify_scope,
                       "recorder_sha256": recorder_sha256,
                       "initial_source_hashes": source_hashes(project, paths, directories, logdir),
                       "initial_protected_hashes": protected_hashes(project, protected, logdir)}
        except (OSError, ValueError, TypeError) as exc:
            parser.error("Invalid initial task metadata: " + str(exc))
        state = {"schema_version": SCHEMA_VERSION, "task_binding": binding,
                 "task_id": request["task_id"], "condition": request["condition"],
                 "project": str(project), "started_at_utc": started_utc,
                 "started_monotonic": started, "operation_count": 0,
                 "public_check_count": 0, "records": 0,
                 "previous_record_sha256": None, "finished": False,
                 **{key: None for key in NATIVE_FIELDS}}
    elif not state_path.exists():
        parser.error("Start the task before using coding tools")
    else:
        state = parse_json(state_path.read_bytes())
        binding = state["task_binding"]
    if state["project"] != str(project) or state["finished"]:
        parser.error("Wrong project or task already frozen")
    limits = binding["limits"]
    elapsed_at_start = started - state["started_monotonic"]
    if elapsed_at_start < 0:
        parser.error("Monotonic task clock is no longer comparable")
    substantive = kind not in {"start", "finish"}
    is_public = kind == "test" and request.get("controlling_public_check") is True
    validation = []
    if kind not in KINDS:
        validation.append("Unknown operation kind")
    if invocation_limits != limits:
        validation.append("Invocation budget differs from frozen start budget")
    if recorder_sha256 != binding["recorder_sha256"]:
        validation.append("Recorder source differs from frozen start hash")
    if "controlling_public_check" in request and not isinstance(request["controlling_public_check"], bool):
        validation.append("controlling_public_check must be boolean")
    if request.get("controlling_public_check") is True and kind != "test":
        validation.append("A controlling public check requires kind=test")
    command, cwd, requested_timeout = None, project, 90.0
    external = "external_response" in request
    external_seconds = request.get("external_elapsed_seconds")
    if external_seconds is not None and (isinstance(external_seconds, bool)
            or not isinstance(external_seconds, (int, float))
            or not math.isfinite(external_seconds) or external_seconds < 0):
        validation.append("external_elapsed_seconds must be finite and nonnegative")
        external_seconds = None
    if kind == "note":
        if not isinstance(request.get("text"), str) or not request["text"]:
            validation.append("A note requires nonempty text")
    elif kind == "finish":
        if not isinstance(request.get("final_report"), str) or not request["final_report"]:
            validation.append("Finish requires the entire nonempty final_report")
    if kind in {"start", "note", "finish"} and ("command" in request or external):
        validation.append("Start, note and finish cannot execute commands or carry external responses")
    elif substantive and kind != "note":
        if external:
            if kind != "navigation" or not isinstance(request.get("tool_name"), str) or not request["tool_name"] or "arguments" not in request or "command" in request:
                validation.append("External responses require navigation, tool_name and arguments, without command")
        else:
            command = request.get("command")
            if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
                validation.append("Command must be a nonempty argv list")
            try:
                if not isinstance(request.get("cwd", "."), str):
                    raise ValueError("cwd must be a string")
                cwd = (project / request.get("cwd", ".")).resolve()
                requested_timeout = float(request.get("timeout", 90))
                if not cwd.is_relative_to(project) or not math.isfinite(requested_timeout) or requested_timeout <= 0:
                    raise ValueError("Invalid working directory or timeout")
            except (ValueError, TypeError) as exc:
                validation.append(str(exc))
    before_sources = after_sources = before_protected = after_protected = None
    snapshot_errors = []
    if is_public:
        before_sources, error = snapshot(project, binding, logdir)
        if error:
            snapshot_errors.append(error)
        before_protected, error = snapshot(project, binding, logdir, protected=True)
        if error:
            snapshot_errors.append(error)
        if binding["public_check_command"] is None or command != binding["public_check_command"] or request.get("cwd", ".") != "." or external:
            validation.append("Controlling public check must exactly match explicit metadata public_check_command at cwd='.'")
        if snapshot_errors or before_protected != binding["initial_protected_hashes"]:
            validation.append("Protected public-check inputs changed or could not be bound")
    rejected = None
    if substantive and state["operation_count"] >= limits["operations"]:
        rejected = "substantive_operation_limit"
    elif substantive and elapsed_at_start >= limits["seconds"]:
        rejected = "task_elapsed_time_limit"
    elif is_public and state["public_check_count"] >= limits["public_checks"]:
        rejected = "public_check_invocation_limit"
    sequence = state["records"] + 1
    directory = logdir / ("operation_%03d" % sequence)
    directory.mkdir()
    stdout_bytes, stderr_bytes, returncode = b"", b"", 0
    timed_out, executed, effective_timeout = False, False, None
    output_origin, display_policy, graphify_filter = "recorder_status", None, None
    final_sources = final_protected = final_work = None
    if rejected:
        stdout_bytes, returncode = ("Operation rejected: " + rejected).encode(), 2
    elif validation:
        stdout_bytes, returncode = ("Invalid operation: " + "; ".join(validation)).encode(), 2
    elif kind == "start":
        stdout_bytes = ("Started " + state["task_id"] + "; multistep recorder active.").encode()
    elif kind == "note":
        stdout_bytes = b"Recorded narrative note."
    elif kind == "finish":
        final_sources, error = snapshot(project, binding, logdir)
        if error:
            snapshot_errors.append(error)
        final_protected, error = snapshot(project, binding, logdir, protected=True)
        if error:
            snapshot_errors.append(error)
        try:
            final_work = work_artifact_hashes(project, logdir)
        except (OSError, ValueError) as exc:
            final_work = {}
            snapshot_errors.append(str(exc))
        stdout_bytes = ("Frozen " + state["task_id"] + "; final report and source hashes recorded.").encode()
    elif external:
        output_origin = "external_response"
        if binding.get("graphify_scope") is not None:
            stdout, graphify_filter = graphify_display(request["external_response"], binding["graphify_scope"], request["tool_name"])
            display_policy = graphify_filter["policy"]
            if graphify_filter["error"]:
                returncode = 2
        else:
            stdout, display_policy = external_display(request["external_response"])
        stdout_bytes = stdout.encode("utf-8")
        if isinstance(request["external_response"], dict) and request["external_response"].get("isError") is True:
            returncode = 1
    else:
        output_origin = "subprocess"
        effective_timeout = min(requested_timeout, max(0.001, limits["seconds"] - (time.monotonic() - state["started_monotonic"])))
        try:
            proc = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True)
            executed = True
            try:
                stdout_bytes, stderr_bytes = proc.communicate(timeout=effective_timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout_bytes, stderr_bytes = proc.communicate()
                timed_out = True
            returncode = proc.returncode
        except (OSError, ValueError) as exc:
            stderr_bytes, returncode = str(exc).encode("utf-8"), 127
    if substantive and not rejected:
        state["operation_count"] += 1
        if is_public:
            state["public_check_count"] += 1
    if is_public:
        after_sources, error = snapshot(project, binding, logdir)
        if error:
            snapshot_errors.append(error)
        after_protected, error = snapshot(project, binding, logdir, protected=True)
        if error:
            snapshot_errors.append(error)
    stdout, stderr = stdout_bytes.decode("utf-8", errors="replace"), stderr_bytes.decode("utf-8", errors="replace")
    raw_output = stdout + ("\n[stderr]\n" + stderr if stderr else "")
    returned, truncated = render_returned(sequence, kind, returncode, timed_out,
                                         raw_output, limits["return_chars"], directory / "raw_output.txt")
    artifacts_data = {"request.json": raw_request, "authored_request.txt": authored_bytes,
                      "stdout.bytes": stdout_bytes, "stderr.bytes": stderr_bytes,
                      "stdout.txt": stdout.encode(), "stderr.txt": stderr.encode(),
                      "raw_output.txt": raw_output.encode(), "returned_text.txt": returned.encode()}
    if external:
        artifacts_data["external_response.json"] = canonical(request["external_response"]) + b"\n"
    if graphify_filter is not None:
        artifacts_data["filtered_external_display.txt"] = stdout.encode()
    if kind == "note" and isinstance(request.get("text"), str):
        artifacts_data["note.txt"] = request["text"].encode()
    if kind == "finish" and isinstance(request.get("final_report"), str):
        artifacts_data["final_report.txt"] = request["final_report"].encode()
    artifacts = {}
    for name, data in artifacts_data.items():
        (directory / name).write_bytes(data)
        artifacts[name] = {"sha256": sha(data), "bytes": len(data)}
    encoder = tiktoken.get_encoding(ENCODING)
    result = public_result(stdout) if is_public and executed else None
    protected_intact = bool(is_public and not snapshot_errors
                            and before_protected == after_protected == binding["initial_protected_hashes"])
    source_unchanged = before_sources == after_sources if is_public and not snapshot_errors else (False if is_public else None)
    successful = bool(is_public and executed and returncode == 0 and not timed_out
                      and result and result.get("fully_passing") is True
                      and protected_intact and source_unchanged)
    finished, finished_utc = time.monotonic(), utc()
    record = {"schema_version": SCHEMA_VERSION, "sequence": sequence, "kind": kind,
              "task_id": state["task_id"], "condition": state["condition"], "purpose": request.get("purpose"),
              "command": command, "cwd": str(cwd),
              "started_at_utc": started_utc, "finished_at_utc": finished_utc,
              "started_monotonic": started, "finished_monotonic": finished,
              "elapsed_at_start_seconds": elapsed_at_start,
              "elapsed_at_finish_seconds": finished - state["started_monotonic"],
              "operation_wall_seconds": finished - started,
              "external_tool_wall_seconds": external_seconds,
              "external_time_scope": "Caller-reported external duration; not added again to task wall time",
              "substantive": substantive, "rejected": rejected,
              "validation_error": "; ".join(validation) if validation else None,
              "returncode": returncode, "timed_out": timed_out,
              "subprocess_executed": executed, "effective_timeout_seconds": effective_timeout,
              "output_origin": output_origin, "external_display_policy": display_policy,
              "graphify_display_filter": graphify_filter,
              "controlling_public_check": is_public, "public_check_executed": is_public and executed,
              "public_result": result, "successful_public_check": successful,
              "source_hashes_at_public_check": before_sources, "source_hashes_after_public_check": after_sources,
              "protected_hashes_before_public_check": before_protected, "protected_hashes_after_public_check": after_protected,
              "source_unchanged_during_public_check": source_unchanged,
              "protected_public_inputs_intact": protected_intact if is_public else None,
              "snapshot_errors": snapshot_errors, "artifacts": artifacts,
              "request_sha256": sha(raw_request), "authored_request_sha256": sha(authored_bytes),
              "authored_output_tokens_o200k": len(encoder.encode(authored_bytes.decode(), disallowed_special=())),
              "authored_request_bytes": len(authored_bytes), "authored_request_characters": len(authored_bytes.decode()),
              "returned_text_tokens_o200k": len(encoder.encode(returned, disallowed_special=())),
              "raw_output_characters": len(raw_output), "returned_text_characters": len(returned),
              "returned_output_truncated": truncated,
              "encoding": ENCODING, "tiktoken_version": TIKTOKEN_VERSION, "measurement_scope": AUTHOR_SCOPE,
              "invocation_limits": invocation_limits, "recorder_sha256": recorder_sha256,
              "previous_record_sha256": state["previous_record_sha256"],
              **{key: None for key in NATIVE_FIELDS}}
    if kind == "start":
        record["task_binding"] = binding
    completed = kind == "finish" and not validation and not rejected
    if completed:
        record.update(final_source_hashes=final_sources, final_protected_hashes=final_protected,
                      final_work_artifact_hashes=final_work,
                      final_report_sha256=sha(request["final_report"].encode()))
        state.update(finished=True, finished_at_utc=finished_utc, finished_monotonic=finished,
                     final_elapsed_seconds=record["elapsed_at_finish_seconds"],
                     final_source_hashes=final_sources, final_protected_hashes=final_protected,
                     final_work_artifact_hashes=final_work,
                     final_report_sha256=record["final_report_sha256"])
    record_bytes = canonical(record) + b"\n"
    (directory / "record.json").write_bytes(record_bytes)
    with (logdir / "journal.jsonl").open("ab") as journal_file:
        journal_file.write(record_bytes)
        journal_file.flush()
        os.fsync(journal_file.fileno())
    state.update(records=sequence, previous_record_sha256=sha(record_bytes))
    write_json(state_path, state)
    if completed:
        journal = [parse_json(line) for line in (logdir / "journal.jsonl").read_bytes().splitlines()]
        bound, last_sequence = final_public_binding(journal, final_sources, final_protected,
                                                  binding["initial_protected_hashes"])
        receipt = {"schema_version": SCHEMA_VERSION, "task_id": state["task_id"], "condition": state["condition"],
                   "workflow": state["condition"], "task_binding": binding,
                   "utc_start": state["started_at_utc"], "utc_end": finished_utc,
                   "elapsed_seconds": state["final_elapsed_seconds"], "operation_count": state["operation_count"],
                   "public_check_count": state["public_check_count"], "operation_log": journal,
                   "final_source_hashes": final_sources, "final_protected_hashes": final_protected,
                   "final_work_artifact_hashes": final_work,
                   "final_public_check_matches_source": bound, "last_executed_public_check_sequence": last_sequence,
                   "public_check_interpretation": "Limited public-check observation; neither task completeness nor private correctness is implied",
                   "frozen": True, "final_report": request["final_report"],
                   "final_report_sha256": state["final_report_sha256"],
                   "token_scope": AUTHOR_SCOPE, "recorder_log_dir": str(logdir),
                   "journal_sha256": sha((logdir / "journal.jsonl").read_bytes()),
                   "final_record_sha256": state["previous_record_sha256"],
                   **{key: None for key in NATIVE_FIELDS}}
        write_json(logdir / "receipt.json", receipt)
        work = project / "_benchmark/work"
        work.mkdir(parents=True, exist_ok=True)
        write_json(work / "receipt.json", receipt)
    sys.stdout.buffer.write(returned.encode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

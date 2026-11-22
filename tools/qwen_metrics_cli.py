#!/usr/bin/env python3
"""Record pinned llama-cli usage without changing model or sampling arguments.

Use this executable as COGNOS_LLAMA_CLI. Required environment variables:
  COGNOS_QWEN_REAL_CLI       path to the unmodified llama-cli executable
  COGNOS_QWEN_METRICS_ROOT   new or existing directory for unique call records

The prefix --seed 42 -t 4 -tb 4 -ngl 0 matches the original experiment wrapper.
Only logging changes: remove --log-disable; append --perf --verbosity 3 and a
per-call --log-file. Keep --no-show-timings and every semantic runtime argument.
Raw stdout is replayed byte-for-byte after the child exits; stderr is retained.
The outer benchmark still owns generation timeouts and process-group cleanup.

Exact counts come from b12359 server_slot::print_timings, not rate arithmetic.
The prompt count is newly evaluated tokens (including template/system tokens).
The generated count is server stats.n_gen, including sampled stop/special tokens;
it is not a tokenizer count of the visible answer. Finish reason is unavailable.
Linux /proc aggregate RSS is sampled; wait4 maxrss is an OS high-water mark of
the largest child/waited descendant, not a summed process-tree high-water mark.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_counters(log: str) -> dict:
    pattern = re.compile(
        r"slot\s+print_timing:\s+id\s+(\d+)\s+\|\s+task\s+(-?\d+)\s+\|\s*"
        r"(prompt eval time|eval time|total time)\s*=\s*([\d.]+)\s+ms\s*/\s*(\d+)\s+tokens"
    )
    entries: dict[tuple[int, int], dict] = {}
    duplicate = False
    for match in pattern.finditer(log):
        slot, task, label, milliseconds, count = match.groups()
        row = entries.setdefault((int(slot), int(task)), {})
        duplicate |= label in row
        row[label] = {"milliseconds": float(milliseconds), "tokens": int(count),
                      "evidence_line": match.group(0)}
    complete = [row for row in entries.values() if len(row) == 3]
    valid = not duplicate and len(entries) == 1 and len(complete) == 1
    row = complete[0] if valid else {}
    if valid:
        valid = row["total time"]["tokens"] == (
            row["prompt eval time"]["tokens"] + row["eval time"]["tokens"])
    cached = re.findall(r"selected slot by LRU, n_tokens = (\d+)", log)
    return {
        "valid_single_completion": valid,
        "source": "llama.cpp b12359 server_slot::print_timings integer counters",
        "prompt_tokens_evaluated": row["prompt eval time"]["tokens"] if valid else None,
        "generated_tokens_including_stop": row["eval time"]["tokens"] if valid else None,
        "total_evaluated_plus_generated_tokens": row["total time"]["tokens"] if valid else None,
        "prompt_evaluation_ms": row["prompt eval time"]["milliseconds"] if valid else None,
        "generation_ms": row["eval time"]["milliseconds"] if valid else None,
        "initial_slot_tokens": int(cached[0]) if len(cached) == 1 else None,
        "finish_reason": None,
        "timing_entries": [{"slot": key[0], "task": key[1], **value}
                           for key, value in entries.items()],
    }


def snapshot_input_files(arguments: list[str], destination: Path) -> list[dict]:
    captured = []
    flags = {"-f": "prompt", "--file": "prompt", "-sysf": "system",
             "--system-prompt-file": "system"}
    for index, value in enumerate(arguments[:-1]):
        if value in flags:
            source = Path(arguments[index + 1])
            target = destination / (flags[value] + "_input.bin")
            target.write_bytes(source.read_bytes())
            captured.append({"kind": flags[value], "original_path": str(source),
                             "captured_path": target.name, "bytes": target.stat().st_size,
                             "sha256": sha256(target)})
    return captured


def tree_rss_kib(pid: int) -> tuple[int, int]:
    pending, visited, rss = [pid], set(), 0
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            status = Path(f"/proc/{current}/status").read_text()
            match = re.search(r"^VmRSS:\s+(\d+)\s+kB$", status, re.M)
            if match:
                rss += int(match.group(1))
            pending.extend(int(child) for child in
                           Path(f"/proc/{current}/task/{current}/children").read_text().split())
        except (OSError, ValueError):
            continue
    return rss, len(visited)


def main() -> int:
    if not sys.argv[1:] or sys.argv[1:] == ["--metrics-help"]:
        print(__doc__)
        return 0
    if not hasattr(os, "wait4"):
        raise RuntimeError("this measurement wrapper requires POSIX wait4")
    real_cli = Path(os.environ["COGNOS_QWEN_REAL_CLI"]).resolve(strict=True)
    root = Path(os.environ["COGNOS_QWEN_METRICS_ROOT"]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    identifier = f"{time.time_ns()}-{os.getpid()}"
    directory = root / identifier
    directory.mkdir()
    arguments = sys.argv[1:]
    forwarded = [arg for arg in arguments if arg != "--log-disable"]
    prefix = ["--seed", "42", "-t", "4", "-tb", "4", "-ngl", "0"]
    command = [str(real_cli), *prefix, *forwarded, "--perf", "--verbosity", "3",
               "--log-file", str(directory / "llama.log")]
    started = time.monotonic()
    metadata = {
        "schema_version": 1, "call_id": identifier,
        "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "incoming_arguments": arguments, "executed_command": command,
        "real_cli_sha256": sha256(real_cli), "wrapper_sha256": sha256(Path(__file__)),
        "storage_root": os.environ.get("COGNOS_STORAGE_ROOT"),
        "attempt_label": Path(os.environ.get("COGNOS_STORAGE_ROOT", "unknown")).name,
        "input_files": snapshot_input_files(arguments, directory),
        "logging_only_changes": ["remove --log-disable", "append --perf --verbosity 3 --log-file"],
        "status": "started",
    }
    write_json(directory / "invocation.json", metadata)
    stop_sampling = threading.Event()
    samples = {"peak_aggregate_rss_kib_sampled": None, "samples": 0,
               "interval_seconds": 0.05, "max_processes_observed": 0}
    child = None
    received_signals = []

    def forward_signal(number, _frame):
        received_signals.append(number)
        if child is not None:
            try:
                os.kill(child.pid, number)
            except ProcessLookupError:
                pass

    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, forward_signal)

    def sample(pid: int) -> None:
        if not Path("/proc").exists():
            return
        with (directory / "rss_samples.jsonl").open("w", encoding="utf-8") as out:
            while not stop_sampling.is_set():
                rss, processes = tree_rss_kib(pid)
                samples["samples"] += 1
                samples["peak_aggregate_rss_kib_sampled"] = max(
                    samples["peak_aggregate_rss_kib_sampled"] or 0, rss)
                samples["max_processes_observed"] = max(samples["max_processes_observed"], processes)
                out.write(json.dumps({"elapsed_seconds": time.monotonic() - started,
                                      "rss_kib": rss, "processes": processes}) + "\n")
                stop_sampling.wait(0.05)

    with (directory / "stdout.bin").open("wb") as stdout, (directory / "stderr.bin").open("wb") as stderr:
        child = subprocess.Popen(command, stdout=stdout, stderr=stderr)
        sampler = threading.Thread(target=sample, args=(child.pid,), daemon=True)
        sampler.start()
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
        stop_sampling.set()
        sampler.join()
    log_path = directory / "llama.log"
    counters = parse_counters(log_path.read_text(errors="replace") if log_path.exists() else "")
    metadata.update({
        "status": "finished", "finished_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "returncode": child.returncode, "elapsed_seconds": time.monotonic() - started,
        "received_signals": received_signals, "counters": counters,
        "resources": {"user_cpu_seconds": usage.ru_utime, "system_cpu_seconds": usage.ru_stime,
                      "wait4_maxrss_kib_largest_process": usage.ru_maxrss, **samples},
        "artifacts": {name: {"sha256": sha256(directory / name),
                              "bytes": (directory / name).stat().st_size}
                      for name in ("stdout.bin", "stderr.bin", "llama.log")
                      if (directory / name).exists()},
        "measurement_notes": [
            "Counts are direct integer log fields; no token counts are inferred from rates.",
            "Fresh CLI process per invocation; initial_slot_tokens records observed pre-request state.",
            "Input files are exact pre-parser bytes; llama-cli may strip one final newline and apply its chat template.",
            "Generated count includes sampled stop/special tokens; finish reason is not exposed here.",
            "Linux wait4 maxrss is KiB for the largest child/waited descendant; sampled aggregate RSS can miss peaks.",
            "Wrapper logging/sampling adds measurement overhead; stdout is replayed without content changes.",
        ],
    })
    write_json(directory / "metrics.json", metadata)
    sys.stdout.buffer.write((directory / "stdout.bin").read_bytes())
    sys.stdout.buffer.flush()
    sys.stderr.buffer.write((directory / "stderr.bin").read_bytes())
    sys.stderr.buffer.flush()
    return child.returncode if child.returncode >= 0 else 128 - child.returncode


if __name__ == "__main__":
    raise SystemExit(main())

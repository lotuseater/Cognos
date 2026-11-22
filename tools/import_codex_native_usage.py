#!/usr/bin/env python3
"""Import native cumulative Codex usage without estimating or double-counting.

This is a metadata-only reader, not an inference client. See
docs/research/codex_native_usage_import.md for supported sources and attestations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from typing import Any


SCHEMA = "cognos.codex-native-usage.v1"
FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
    "cache_write_input_tokens",
)
CAMEL = {
    "input_tokens": "inputTokens",
    "cached_input_tokens": "cachedInputTokens",
    "output_tokens": "outputTokens",
    "reasoning_output_tokens": "reasoningOutputTokens",
    "total_tokens": "totalTokens",
    "cache_write_input_tokens": "cacheWriteInputTokens",
}


class UsageUnavailable(ValueError):
    """The supplied evidence cannot support an actual usage measurement."""


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise UsageUnavailable("duplicate JSON object key")
        result[key] = value
    return result


def _nonfinite(_: str) -> None:
    raise UsageUnavailable("non-finite JSON number")


def _json(data: bytes | str) -> Any:
    try:
        return json.loads(data, object_pairs_hook=_object, parse_constant=_nonfinite)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise UsageUnavailable("invalid UTF-8 or JSON") from exc


def _identity(value: Any, field: str) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or any(ord(char) < 32 for char in value)):
        raise UsageUnavailable(f"invalid {field} metadata")
    return value


def _counters(value: Any, *, camel: bool = False,
              require_total: bool = True) -> dict[str, int | None]:
    if not isinstance(value, dict):
        raise UsageUnavailable("native usage counters are not an object")
    result: dict[str, int | None] = {}
    for field in FIELDS:
        key = CAMEL[field] if camel else field
        number = value.get(key)
        required = field in {"input_tokens", "output_tokens"}
        required = required or (field == "total_tokens" and require_total)
        if number is None:
            if required:
                raise UsageUnavailable(f"missing native counter: {field}")
            result[field] = None
        elif type(number) is not int or number < 0:
            raise UsageUnavailable(f"native counter is not a nonnegative integer: {field}")
        else:
            result[field] = number
    input_tokens = result["input_tokens"]
    output_tokens = result["output_tokens"]
    assert isinstance(input_tokens, int) and isinstance(output_tokens, int)
    expected_total = input_tokens + output_tokens
    if result["total_tokens"] is None:
        result["total_tokens"] = expected_total
    elif result["total_tokens"] != expected_total:
        raise UsageUnavailable(
            "native total differs from input + output; estimate-only/context totals are not usage")
    cached = result["cached_input_tokens"]
    reasoning = result["reasoning_output_tokens"]
    if cached is not None and cached > input_tokens:
        raise UsageUnavailable("cached input exceeds input tokens")
    if reasoning is not None and reasoning > output_tokens:
        raise UsageUnavailable("reasoning output exceeds output tokens")
    return result


def _measurement(counters: dict[str, int | None] | None) -> dict[str, int | None]:
    result = {field: None for field in FIELDS}
    result["uncached_input_tokens"] = None
    if counters is not None:
        result.update(counters)
        cached = counters["cached_input_tokens"]
        if cached is not None:
            result["uncached_input_tokens"] = counters["input_tokens"] - cached
    return result


def _baseline(path: Path, runtime_version: str) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = path.read_bytes()
    data = _json(raw)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise UsageUnavailable("baseline is not an importer v1 measurement")
    if data.get("status") not in {"available", "checkpoint_available"}:
        raise UsageUnavailable("baseline does not contain available native usage")
    attestations = data.get("attestations")
    if (not isinstance(attestations, dict)
            or attestations.get("native_counter_source") is not True
            or attestations.get("capture_complete") is not True):
        raise UsageUnavailable("baseline lacks native-source/capture attestations")
    if data.get("runtime_version") != runtime_version:
        raise UsageUnavailable("baseline runtime version differs from capture runtime version")
    thread_id = _identity(data.get("thread_id"), "baseline thread ID")
    source = data.get("source")
    if (not isinstance(source, dict)
            or source.get("format") not in {"app-server", "rollout", "exec"}
            or not isinstance(source.get("sha256"), str)
            or len(source["sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in source["sha256"])):
        raise UsageUnavailable("baseline lacks supported source provenance")
    counters = _counters(data.get("native_usage_final_snapshot"))
    return counters, {
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "source_sha256": source["sha256"],
        "source_format": source["format"],
        "thread_id": thread_id,
        "runtime_version": runtime_version,
    }


def import_usage(path: Path, *, runtime_version: str,
                 native_source: bool = False, capture_complete: bool = False,
                 fresh_thread: bool = False, baseline_path: Path | None = None,
                 checkpoint: bool = False,
                 thread_id: str | None = None,
                 confirmed_zero_evidence: str | None = None,
                 process_exit_code: int | None = None,
                 stderr_path: Path | None = None) -> dict[str, Any]:
    """Return an available measurement, or an unavailable record with null counts.

    Attestations are supplied by the capture operator; they do not cryptographically
    prove origin or completeness. No usage is inferred from arbitrary event text.
    """
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "status": "unavailable",
        "runtime_version": runtime_version,
        "thread_id": None,
        "source": {"filename": path.name, "sha256": None, "bytes": None,
                   "format": None},
        "attestations": {
            "native_counter_source": native_source,
            "capture_complete": capture_complete,
            "fresh_thread": fresh_thread,
            "confirmed_zero_evidence": confirmed_zero_evidence,
        },
        "scope": "checkpoint" if checkpoint else "fresh_thread" if fresh_thread else "baseline_difference",
        "baseline": None,
        "native_usage": _measurement(None),
        "native_usage_final_snapshot": None,
        "events": {"lines": 0, "native_snapshots": 0, "duplicate_snapshots": 0,
                   "ignored_last_only_records": 0, "completion_events": 0,
                   "failure_events": 0},
        "errors": [],
        "diagnostics": {"usage_state": "unavailable", "process_exit_code": process_exit_code,
                        "stderr": None, "initialization_error_marker_observed": False},
        "notes": [
            "Output tokens include reasoning; input tokens include cached input.",
            "Cumulative snapshots are not summed; last-token/context estimates are not used.",
            "This record contains counters and provenance only, not prompt or reasoning text.",
            "Native source and complete capture are operator attestations, not authenticity proofs.",
        ],
    }
    digest = hashlib.sha256()
    size = 0
    first_error: str | None = None
    current_thread: str | None = None
    source_format: str | None = None
    final: dict[str, int | None] | None = None
    last_known: dict[str, int] = {}
    baseline: dict[str, int | None] | None = None
    baseline_meta: dict[str, Any] | None = None
    fork_history = False

    def identify(value: Any) -> None:
        nonlocal current_thread
        candidate = _identity(value, "thread ID")
        if current_thread is not None and current_thread != candidate:
            raise UsageUnavailable("mixed thread identities; isolate one thread before importing")
        current_thread = candidate

    def snapshot(value: Any, kind: str, inline_thread: Any = None) -> None:
        nonlocal final, source_format
        if inline_thread is not None:
            identify(inline_thread)
        if current_thread is None:
            raise UsageUnavailable("usage snapshot has no thread identity; supply --thread-id")
        if source_format is not None and source_format != kind:
            raise UsageUnavailable("mixed native source formats; do not combine mirrored usage streams")
        source_format = kind
        counters = _counters(value, camel=kind == "app-server", require_total=kind != "exec")
        if final is None and baseline is not None:
            for field, number in counters.items():
                start = baseline[field]
                if number is not None and start is not None and number < start:
                    raise UsageUnavailable(
                        f"continuation starts below baseline: {field}; older historical replay is unsupported")
        for field, number in counters.items():
            if number is not None:
                if field in last_known and number < last_known[field]:
                    raise UsageUnavailable(f"decreasing/reset cumulative native counter: {field}")
                last_known[field] = number
        report["events"]["native_snapshots"] += 1
        if final == counters:
            report["events"]["duplicate_snapshots"] += 1
        final = counters

    try:
        _identity(runtime_version, "runtime version")
        if process_exit_code is not None and type(process_exit_code) is not int:
            raise UsageUnavailable("process exit code is not an integer")
        if stderr_path is not None:
            stderr = stderr_path.read_bytes()
            report["diagnostics"]["stderr"] = {
                "filename": stderr_path.name,
                "sha256": hashlib.sha256(stderr).hexdigest(), "bytes": len(stderr),
            }
            report["diagnostics"]["initialization_error_marker_observed"] = (
                b"failed to initialize in-process app-server client" in stderr.lower())
        if type(native_source) is not bool or not native_source:
            raise UsageUnavailable("native runtime counter source has not been attested")
        if type(capture_complete) is not bool or not capture_complete:
            raise UsageUnavailable("capture completeness has not been attested")
        if (type(fresh_thread) is not bool or type(checkpoint) is not bool
                or sum((fresh_thread, checkpoint, baseline_path is not None)) != 1):
            raise UsageUnavailable("choose exactly one: confirmed fresh thread, explicit baseline, or checkpoint")
        if confirmed_zero_evidence is not None:
            _identity(confirmed_zero_evidence, "confirmed-zero evidence")
        if thread_id is not None:
            identify(thread_id)
        if baseline_path is not None:
            baseline, baseline_meta = _baseline(baseline_path, runtime_version)
            identify(baseline_meta["thread_id"])
            report["baseline"] = baseline_meta
    except (OSError, UsageUnavailable) as exc:
        first_error = str(exc)

    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise UsageUnavailable("capture must be a completed regular file")
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise UsageUnavailable("capture must be a completed regular file")
            for line_number, raw in enumerate(stream, 1):
                digest.update(raw)
                size += len(raw)
                report["events"]["lines"] = line_number
                if first_error is not None or not raw.strip():
                    continue
                try:
                    event = _json(raw)
                    if not isinstance(event, dict):
                        raise UsageUnavailable("JSONL event is not an object")
                    kind = event.get("type")
                    method = event.get("method")
                    if kind == "session_meta":
                        payload = event.get("payload")
                        if not isinstance(payload, dict):
                            raise UsageUnavailable("invalid rollout session metadata")
                        identify(payload.get("id"))
                        fork_history |= bool(payload.get("forked_from_id"))
                    elif kind == "thread.started":
                        identify(event.get("thread_id"))
                    elif method == "thread/started":
                        params = event.get("params")
                        thread = params.get("thread") if isinstance(params, dict) else None
                        if not isinstance(thread, dict):
                            raise UsageUnavailable("invalid app-server thread metadata")
                        identify(thread.get("id"))
                        fork_history |= bool(thread.get("forkedFromId"))
                    elif method == "thread/tokenUsage/updated":
                        params = event.get("params")
                        if not isinstance(params, dict):
                            raise UsageUnavailable("invalid app-server usage parameters")
                        if params.get("threadId") is not None:
                            identify(params["threadId"])
                        usage = params.get("tokenUsage")
                        if not isinstance(usage, dict):
                            raise UsageUnavailable("invalid app-server usage payload")
                        if usage.get("total") is None:
                            report["events"]["ignored_last_only_records"] += 1
                        else:
                            snapshot(usage["total"], "app-server", params.get("threadId"))
                    elif kind == "event_msg":
                        payload = event.get("payload")
                        if isinstance(payload, dict) and payload.get("type") == "token_count":
                            info = payload.get("info")
                            if info is None:
                                report["events"]["ignored_last_only_records"] += 1
                            elif not isinstance(info, dict):
                                raise UsageUnavailable("invalid rollout token-count info")
                            elif info.get("total_token_usage") is None:
                                report["events"]["ignored_last_only_records"] += 1
                            else:
                                snapshot(info["total_token_usage"], "rollout")
                    elif kind == "turn.completed":
                        report["events"]["completion_events"] += 1
                        if event.get("thread_id") is not None:
                            identify(event["thread_id"])
                        if event.get("usage") is not None:
                            snapshot(event["usage"], "exec", event.get("thread_id"))
                    elif kind == "turn.failed":
                        report["events"]["failure_events"] += 1
                except UsageUnavailable as exc:
                    first_error = f"line {line_number}: {exc}"
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                first_error = first_error or "capture changed while reading; freeze it before importing"
        report["source"].update(sha256=digest.hexdigest(), bytes=size, format=source_format)
    except (OSError, UsageUnavailable) as exc:
        # Do not expose arbitrary source contents or a partial measurement.
        first_error = first_error or f"cannot read completed capture: {exc}"

    report["thread_id"] = current_thread
    if first_error is None:
        try:
            if final is None:
                raise UsageUnavailable("no usable native cumulative usage snapshot was found")
            if fork_history and fresh_thread:
                raise UsageUnavailable("fork history is present; a fresh-thread attestation is insufficient")
            if baseline_meta is not None and baseline_meta["source_format"] != source_format:
                raise UsageUnavailable("baseline and capture use different native source formats")
            if baseline is None:
                interval = dict(final)
            else:
                interval = {
                    key: final[key] - baseline[key]
                    if final[key] is not None and baseline[key] is not None else None
                    for key in FIELDS
                }
                interval = _counters(interval)
            if interval["total_tokens"] == 0 and confirmed_zero_evidence is None:
                raise UsageUnavailable(
                    "all-zero usage is unconfirmed; an exec default or stale snapshot is not evidence of zero consumption")
            report["status"] = "checkpoint_available" if checkpoint else "available"
            report["diagnostics"]["usage_state"] = report["status"]
            if not checkpoint:
                report["native_usage"] = _measurement(interval)
            else:
                report["notes"].append(
                    "Checkpoint only: final cumulative counters can seed a later baseline; task usage is not attributed.")
            report["native_usage_final_snapshot"] = final
        except UsageUnavailable as exc:
            first_error = str(exc)
    if first_error is not None:
        report["errors"].append(first_error)
        if "no usable native cumulative usage snapshot" in first_error:
            if (process_exit_code is not None and process_exit_code != 0
                    and report["diagnostics"]["initialization_error_marker_observed"]):
                report["diagnostics"]["usage_state"] = "initialization_failed_no_counters"
            else:
                report["diagnostics"]["usage_state"] = "native_counters_missing"
        elif "all-zero usage is unconfirmed" in first_error:
            report["diagnostics"]["usage_state"] = "zero_usage_unconfirmed"
        else:
            report["diagnostics"]["usage_state"] = "invalid_or_incomplete_counter_evidence"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="completed native JSONL capture")
    parser.add_argument("--runtime-version", required=True, help="actual capturing Codex version")
    parser.add_argument("--native-source", action="store_true",
                        help="attest this is native runtime data, not estimated or synthetic counters")
    parser.add_argument("--capture-complete", action="store_true",
                        help="attest the intended interval is complete, including its final usage update")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--fresh-thread", action="store_true",
                       help="attest no resumed/forked/inherited usage precedes this capture")
    scope.add_argument("--baseline", type=Path,
                       help="previous report for the same thread/format; capture must continue at or after its counters")
    scope.add_argument("--checkpoint", action="store_true",
                       help="save a starting cumulative checkpoint; do not attribute task usage")
    parser.add_argument("--thread-id", help="expected ID, or identity for a metadata-stripped capture")
    parser.add_argument("--confirmed-zero-evidence",
                        help="specific external evidence that a zero interval is genuine, not a default")
    parser.add_argument("--process-exit-code", type=int,
                        help="captured CLI exit code; failed-task usage can still be measurable")
    parser.add_argument("--stderr-capture", type=Path,
                        help="optional stderr provenance and initialization-marker diagnosis; text is not exported")
    parser.add_argument("--output", type=Path, help="write metadata JSON here; otherwise print to stdout")
    args = parser.parse_args(argv)
    report = import_usage(
        args.capture, runtime_version=args.runtime_version, native_source=args.native_source,
        capture_complete=args.capture_complete, fresh_thread=args.fresh_thread,
        baseline_path=args.baseline, checkpoint=args.checkpoint, thread_id=args.thread_id,
        confirmed_zero_evidence=args.confirmed_zero_evidence,
        process_exit_code=args.process_exit_code, stderr_path=args.stderr_capture,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        evidence_paths = [args.capture, *(path for path in (args.baseline, args.stderr_capture)
                                         if path is not None)]
        protected = {path.resolve() for path in evidence_paths}
        same_file = (args.output.exists() and any(
            path.exists() and os.path.samefile(args.output, path) for path in evidence_paths))
        if args.output.resolve() in protected or same_file:
            parser.error("output must not overwrite capture or baseline evidence")
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0 if report["status"] in {"available", "checkpoint_available"} else 2


if __name__ == "__main__":
    raise SystemExit(main())

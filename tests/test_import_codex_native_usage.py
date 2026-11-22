"""Offline accounting tests. Every event here is SYNTHETIC, not model usage data."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "import_codex_native_usage.py"
SPEC = importlib.util.spec_from_file_location("native_usage", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def counts(input_tokens=100, cached=40, output=25, reasoning=15, cache_write=7):
    return {"input_tokens": input_tokens, "cached_input_tokens": cached,
            "output_tokens": output, "reasoning_output_tokens": reasoning,
            "total_tokens": input_tokens + output, "cache_write_input_tokens": cache_write}


def rollout(value, last=None):
    return {"type": "event_msg", "payload": {"type": "token_count", "info": {
        "total_token_usage": value, "last_token_usage": last}}}


def appserver(value, thread="synthetic-thread"):
    return {"method": "thread/tokenUsage/updated", "params": {
        "threadId": thread, "turnId": "synthetic-turn",
        "tokenUsage": {"total": {MODULE.CAMEL[key]: number for key, number in value.items()},
                       "last": {"totalTokens": 999999}}}}


def exec_event(value):
    return {"type": "turn.completed", "usage": value}


class NativeUsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-native-usage-test-")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.capture = self.directory / "synthetic.jsonl"

    def write(self, events):
        self.capture.write_text("".join(json.dumps(event) + "\n" for event in events))

    def measure(self, events=None, **overrides):
        if events is not None:
            self.write(events)
        kwargs = {"runtime_version": "synthetic-test-version", "native_source": True,
                  "capture_complete": True, "fresh_thread": True}
        kwargs.update(overrides)
        return MODULE.import_usage(self.capture, **kwargs)

    def unavailable(self, result, reason):
        self.assertEqual(result["status"], "unavailable")
        self.assertTrue(all(value is None for value in result["native_usage"].values()))
        self.assertIsNone(result["native_usage_final_snapshot"])
        self.assertIn(reason, " ".join(result["errors"]))

    def baseline(self, value=None, kind="app-server"):
        value = value or counts()
        if kind == "exec":
            events = [{"type": "thread.started", "thread_id": "synthetic-thread"}, exec_event(value)]
        else:
            events = [appserver(value)]
        measured = self.measure(events)
        self.assertEqual(measured["status"], "available")
        path = self.directory / "synthetic-baseline.json"
        path.write_text(json.dumps(measured))
        return path

    def test_final_cumulative_total_not_sum_of_repeated_snapshots(self):
        first = counts()
        final = counts(220, 90, 60, 35, 11)
        result = self.measure([appserver(first), appserver(first), appserver(final), appserver(final)])
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"], {**final, "uncached_input_tokens": 130})
        self.assertEqual(result["native_usage"]["total_tokens"], 280)
        self.assertEqual(result["events"]["duplicate_snapshots"], 2)
        self.assertEqual(result["events"]["native_snapshots"], 4)

    def test_cache_and_reasoning_are_subsets_not_added_again(self):
        result = self.measure([appserver(counts())])
        self.assertEqual(result["native_usage"]["total_tokens"], 125)
        self.assertEqual(result["native_usage"]["uncached_input_tokens"], 60)
        self.assertEqual(result["native_usage"]["cache_write_input_tokens"], 7)

    def test_baseline_difference_accepts_repeated_baseline_then_charges_only_interval(self):
        base = self.baseline()
        result = self.measure([appserver(counts()), appserver(counts(220, 90, 60, 35, 11))],
                              fresh_thread=False, baseline_path=base)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"], {
            "input_tokens": 120, "cached_input_tokens": 50, "output_tokens": 35,
            "reasoning_output_tokens": 20, "total_tokens": 155,
            "cache_write_input_tokens": 4, "uncached_input_tokens": 70})
        self.assertEqual(result["native_usage_final_snapshot"]["total_tokens"], 280)
        self.assertEqual(result["baseline"]["file_sha256"], hashlib.sha256(base.read_bytes()).hexdigest())

    def test_resumed_exec_completion_is_cumulative_and_needs_baseline(self):
        base = self.baseline(kind="exec")
        events = [{"type": "thread.started", "thread_id": "synthetic-thread"},
                  exec_event(counts(220, 90, 60, 35, 11))]
        result = self.measure(events, fresh_thread=False, baseline_path=base)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 155)
        self.unavailable(self.measure(events, fresh_thread=False), "exactly one")

    def test_exec_without_optional_fields_preserves_unknown_subsets(self):
        result = self.measure([{"type": "thread.started", "thread_id": "synthetic-thread"},
                               exec_event({"input_tokens": 17, "output_tokens": 8})])
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 25)
        for field in ("cached_input_tokens", "reasoning_output_tokens", "cache_write_input_tokens",
                      "uncached_input_tokens"):
            self.assertIsNone(result["native_usage"][field])

    def test_missing_baseline_optional_field_does_not_create_interval_estimate(self):
        initial = counts()
        initial.pop("reasoning_output_tokens")
        base = self.baseline(initial)
        result = self.measure([appserver(counts(220, 90, 60, 35, 11))],
                              fresh_thread=False, baseline_path=base)
        self.assertEqual(result["status"], "available")
        self.assertIsNone(result["native_usage"]["reasoning_output_tokens"])

    def test_rollout_reemitted_last_and_context_estimates_are_never_summed(self):
        zero_components_with_context_estimate = counts(0, 0, 0, 0, 0)
        zero_components_with_context_estimate["total_tokens"] = 9000
        events = [{"type": "session_meta", "payload": {"id": "synthetic-thread"}},
                  rollout(counts(), zero_components_with_context_estimate),
                  rollout(counts(), counts()),
                  rollout(None, zero_components_with_context_estimate)]
        result = self.measure(events)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 125)
        self.assertEqual(result["events"]["ignored_last_only_records"], 1)

    def test_last_only_records_do_not_establish_actual_usage(self):
        result = self.measure([rollout(None, counts())], thread_id="synthetic-thread")
        self.unavailable(result, "no usable native")

    def test_context_estimate_in_total_is_rejected(self):
        value = counts(0, 0, 0, 0, 0)
        value["total_tokens"] = 8123
        self.unavailable(self.measure([appserver(value)]), "estimate-only/context")

    def test_all_zero_exec_default_is_unavailable_without_specific_evidence(self):
        events = [{"type": "thread.started", "thread_id": "synthetic-thread"},
                  exec_event(counts(0, 0, 0, 0, 0))]
        self.unavailable(self.measure(events), "all-zero usage is unconfirmed")
        result = self.measure(events, confirmed_zero_evidence="SYNTHETIC controlled zero-counter fixture")
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 0)

    def test_zero_interval_also_requires_confirmation(self):
        base = self.baseline()
        self.unavailable(self.measure([appserver(counts())], fresh_thread=False, baseline_path=base),
                         "all-zero usage is unconfirmed")

    def test_counter_validation_rejects_bad_types_ranges_and_subset_arithmetic(self):
        cases = [("input_tokens", True), ("input_tokens", 100.0), ("input_tokens", -1),
                 ("cached_input_tokens", 101), ("reasoning_output_tokens", 26),
                 ("total_tokens", 150), ("input_tokens", None)]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                modified = counts()
                modified[field] = value
                result = self.measure([appserver(modified)])
                self.assertEqual(result["status"], "unavailable")
                self.assertTrue(all(number is None for number in result["native_usage"].values()))

    def test_reset_rejected_even_after_valid_snapshot(self):
        self.unavailable(self.measure([appserver(counts(220, 90, 60, 35, 11)), appserver(counts())]),
                         "decreasing/reset")

    def test_optional_counter_reset_is_detected_across_missing_field(self):
        middle = counts(130, 60, 35, 20, 9)
        middle.pop("reasoning_output_tokens")
        final = counts(220, 90, 60, 14, 11)
        self.unavailable(self.measure([appserver(counts()), appserver(middle), appserver(final)]),
                         "reasoning_output_tokens")

    def test_baseline_greater_than_final_or_invalid_interval_subset_is_rejected(self):
        base = self.baseline()
        self.unavailable(self.measure([appserver(counts(90, 40, 20, 15, 7))],
                                      fresh_thread=False, baseline_path=base), "continuation starts below baseline")
        self.unavailable(self.measure([appserver(counts(110, 60, 30, 15, 8))],
                                      fresh_thread=False, baseline_path=base), "cached input exceeds")

    def test_mixed_threads_and_wrong_expected_identity_are_rejected(self):
        self.unavailable(self.measure([appserver(counts()), appserver(counts(), "other-thread")]),
                         "mixed thread")
        self.unavailable(self.measure([appserver(counts())], thread_id="wrong-thread"), "mixed thread")

    def test_continuation_reset_below_baseline_then_recovery_is_rejected(self):
        base = self.baseline()
        events = [appserver(counts(50, 20, 10, 5, 3)), appserver(counts(220, 90, 60, 35, 11))]
        self.unavailable(self.measure(events, fresh_thread=False, baseline_path=base),
                         "continuation starts below baseline")

    def test_ignored_usage_record_cannot_smuggle_another_thread_identity(self):
        no_total = appserver(counts(), "other-thread")
        no_total["params"]["tokenUsage"]["total"] = None
        self.unavailable(self.measure([appserver(counts()), no_total]), "mixed thread")

    def test_mixed_mirrored_source_formats_are_rejected(self):
        self.unavailable(self.measure([appserver(counts()), exec_event(counts())]), "mixed native source")

    def test_unknown_thread_is_rejected_and_explicit_identity_supported(self):
        events = [rollout(counts())]
        self.unavailable(self.measure(events), "no thread identity")
        self.assertEqual(self.measure(events, thread_id="synthetic-thread")["status"], "available")

    def test_fork_history_cannot_be_claimed_fresh(self):
        events = [{"type": "session_meta", "payload": {
            "id": "synthetic-thread", "forked_from_id": "parent-thread"}}, rollout(counts())]
        self.unavailable(self.measure(events), "fork history")

    def test_attestations_and_scope_are_required(self):
        events = [appserver(counts())]
        self.unavailable(self.measure(events, native_source=False), "source has not been attested")
        self.unavailable(self.measure(events, capture_complete=False), "completeness has not been attested")
        self.unavailable(self.measure(events, fresh_thread=False), "exactly one")
        base = self.baseline()
        self.unavailable(self.measure(events, baseline_path=base), "exactly one")

    def test_baseline_version_format_and_identity_must_match(self):
        base = self.baseline()
        self.unavailable(self.measure([appserver(counts(220, 90, 60, 35, 11))], fresh_thread=False,
                                      baseline_path=base, runtime_version="different-version"), "runtime version")
        self.unavailable(self.measure([appserver(counts(), "different-thread")], fresh_thread=False,
                                      baseline_path=base), "mixed thread")
        self.unavailable(self.measure([exec_event(counts(220, 90, 60, 35, 11))], fresh_thread=False,
                                      baseline_path=base), "different native source formats")

    def test_baseline_interval_is_not_subtracted_instead_of_final_snapshot(self):
        first = self.baseline()
        second_result = self.measure([appserver(counts(220, 90, 60, 35, 11))],
                                     fresh_thread=False, baseline_path=first)
        second = self.directory / "second-baseline.json"
        second.write_text(json.dumps(second_result))
        third = self.measure([appserver(counts(250, 100, 70, 40, 13))],
                             fresh_thread=False, baseline_path=second)
        self.assertEqual(third["status"], "available")
        self.assertEqual(third["native_usage"]["total_tokens"], 40)

    def test_existing_thread_checkpoint_enables_baseline_without_fresh_attestation(self):
        checkpoint = self.measure([appserver(counts())], fresh_thread=False, checkpoint=True)
        self.assertEqual(checkpoint["status"], "checkpoint_available")
        self.assertEqual(checkpoint["scope"], "checkpoint")
        self.assertTrue(all(value is None for value in checkpoint["native_usage"].values()))
        self.assertEqual(checkpoint["native_usage_final_snapshot"]["total_tokens"], 125)
        path = self.directory / "synthetic-checkpoint.json"
        path.write_text(json.dumps(checkpoint))
        result = self.measure([appserver(counts(220, 90, 60, 35, 11))],
                              fresh_thread=False, baseline_path=path)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 155)

    def test_checkpoint_allows_forked_history_but_does_not_charge_it_to_task(self):
        events = [{"type": "session_meta", "payload": {
            "id": "synthetic-thread", "forked_from_id": "parent-thread"}}, rollout(counts())]
        result = self.measure(events, fresh_thread=False, checkpoint=True)
        self.assertEqual(result["status"], "checkpoint_available")
        self.assertIsNone(result["native_usage"]["total_tokens"])

    def test_invalid_tail_rejects_partial_good_measurement(self):
        self.write([appserver(counts())])
        with self.capture.open("a") as stream:
            stream.write('{"broken":\n')
        self.unavailable(self.measure(), "line 2: invalid UTF-8 or JSON")

    def test_duplicate_keys_nonfinite_and_nonobject_json_are_rejected(self):
        for text in ('{"type":"a","type":"b"}\n', '{"value":NaN}\n', '[]\n'):
            with self.subTest(text=text):
                self.capture.write_text(text)
                self.assertEqual(self.measure()["status"], "unavailable")

    def test_source_hash_is_exact_and_payload_text_is_not_exported(self):
        secret_marker = "SYNTHETIC_PRIVATE_PROMPT_AND_REASONING_MARKER"
        result = self.measure([{"type": "item.completed", "item": {"text": secret_marker}},
                               appserver(counts())])
        self.assertEqual(result["source"]["sha256"], hashlib.sha256(self.capture.read_bytes()).hexdigest())
        self.assertEqual(result["source"]["bytes"], self.capture.stat().st_size)
        self.assertNotIn(secret_marker, json.dumps(result))

    def test_absent_empty_or_nonusage_logs_never_become_zero(self):
        self.unavailable(self.measure(), "cannot read completed capture")
        self.unavailable(self.measure([]), "no usable native")
        self.unavailable(self.measure([{"type": "turn.failed", "error": {"message": "synthetic failure"}}]),
                         "no usable native")

    def test_initialization_failure_is_distinguished_from_missing_or_zero_usage(self):
        stderr = self.directory / "stderr.log"
        stderr.write_text("failed to initialize in-process app-server client: Read-only file system (os error 30)\n")
        result = self.measure([], process_exit_code=1, stderr_path=stderr)
        self.unavailable(result, "no usable native")
        self.assertEqual(result["diagnostics"]["usage_state"], "initialization_failed_no_counters")
        self.assertEqual(result["diagnostics"]["stderr"]["sha256"], hashlib.sha256(stderr.read_bytes()).hexdigest())
        self.assertEqual(self.measure([])["diagnostics"]["usage_state"], "native_counters_missing")
        zero = self.measure([appserver(counts(0, 0, 0, 0, 0))])
        self.assertEqual(zero["diagnostics"]["usage_state"], "zero_usage_unconfirmed")

    def test_failed_task_can_have_real_accountable_usage_without_claiming_success(self):
        result = self.measure([appserver(counts()), {"type": "turn.failed"}], process_exit_code=1)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["native_usage"]["total_tokens"], 125)
        self.assertEqual(result["diagnostics"]["process_exit_code"], 1)
        self.assertEqual(result["events"]["failure_events"], 1)

    def test_cli_gate_status_and_evidence_overwrite_protection(self):
        self.write([appserver(counts())])
        command = [sys.executable, str(SCRIPT), str(self.capture), "--runtime-version", "synthetic-test-version",
                   "--native-source", "--capture-complete", "--fresh-thread"]
        valid = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout)["status"], "available")
        source_bytes = self.capture.read_bytes()
        protected = subprocess.run(command + ["--output", str(self.capture)], capture_output=True, text=True)
        self.assertNotEqual(protected.returncode, 0)
        self.assertEqual(self.capture.read_bytes(), source_bytes)
        blocked = subprocess.run(command[:-1], capture_output=True, text=True)
        self.assertEqual(blocked.returncode, 2)
        self.assertEqual(json.loads(blocked.stdout)["status"], "unavailable")

    def test_cli_output_hardlinks_cannot_overwrite_any_evidence_file(self):
        baseline = self.baseline()
        self.write([appserver(counts(220, 90, 60, 35, 11))])
        stderr = self.directory / "stderr.log"
        stderr.write_text("synthetic stderr evidence\n")
        command = [sys.executable, str(SCRIPT), str(self.capture), "--runtime-version", "synthetic-test-version",
                   "--native-source", "--capture-complete", "--baseline", str(baseline),
                   "--stderr-capture", str(stderr)]
        for original in (self.capture, baseline, stderr):
            with self.subTest(original=original.name):
                before = original.read_bytes()
                hardlink = self.directory / (original.name + ".hardlink")
                hardlink.hardlink_to(original)
                result = subprocess.run(command + ["--output", str(hardlink)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(original.read_bytes(), before)
                self.assertIn("must not overwrite", result.stderr)


if __name__ == "__main__":
    unittest.main()

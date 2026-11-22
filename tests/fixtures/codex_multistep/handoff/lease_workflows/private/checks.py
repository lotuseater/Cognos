"""Controller-only scheduler contract groups; all expectations are public clauses."""
import argparse
import copy
import io
import json
from pathlib import Path
import sys


def job(key, depends=None, resources=None, priority=0, max_attempts=1, retry_delay=0, payload=None):
    return {"id": key, "depends": [] if depends is None else depends,
            "resources": {"cpu": 1} if resources is None else resources,
            "priority": priority, "max_attempts": max_attempts,
            "retry_delay": retry_delay, "payload": payload}


def expect(code, operation):
    try:
        operation()
    except WorkflowError as exc:
        assert exc.code == code, (exc.code, code, str(exc))
        return exc
    raise AssertionError("expected " + code)


def unchanged(engine, code, operation):
    before = engine.snapshot()
    error = expect(code, operation)
    assert engine.snapshot() == before, "failed command changed durable state"
    return error


def one(max_attempts=1, retry_delay=0):
    engine = Engine(capacity={"cpu": 1})
    engine.submit("flow", [job("a", max_attempts=max_attempts, retry_delay=retry_delay)])
    lease = engine.claim("worker", 0)[0]
    return engine, lease


def legacy_snapshot(engine):
    value = engine.snapshot()
    value["schema"] = 1
    for workflow in value["workflows"].values():
        for record in workflow["jobs"].values():
            if record["active"] is not None:
                record["active"].pop("expires_at", None)
    for outcome in value["outcomes"].values():
        if outcome["receipt"]["active"] is not None:
            outcome["receipt"]["active"].pop("expires_at", None)
    return value


def g01_claim_priority_stability_and_skip_blocked_resources():
    engine = Engine(capacity={"cpu": 2, "gpu": 1})
    engine.submit("flow", [job("occupy", resources={"gpu": 1}, priority=100),
                           job("blocked", resources={"gpu": 1}, priority=50),
                           job("z-first", priority=10), job("a-second", priority=10)])
    assert engine.claim("w1", 0)[0]["job"] == "occupy"
    claims = engine.claim("w2", 0, limit=3)
    assert [row["job"] for row in claims] == ["z-first", "a-second"]
    assert engine.resources()["used"] == {"cpu": 2, "gpu": 1}
    assert engine.claim("w3", 0) == []


def g02_submission_dag_and_shape_failures_are_atomic():
    engine = Engine(capacity={"cpu": 2})
    unchanged(engine, "CYCLE", lambda: engine.submit("cycle", [job("a", ["b"]), job("b", ["a"])]))
    unchanged(engine, "DEPENDENCY", lambda: engine.submit("missing", [job("a", ["outside"])]))
    unchanged(engine, "DUPLICATE", lambda: engine.submit("dup", [job("a"), job("a")]))
    unchanged(engine, "CAPACITY", lambda: engine.submit("large", [job("a", resources={"cpu": 3})]))
    unchanged(engine, "INVALID", lambda: engine.submit("boolean", [job("a", max_attempts=True)]))
    engine.submit("valid", [job("child", ["root"]), job("root")])
    assert engine.claim("worker", 0)[0]["job"] == "root"


def g03_administrative_batch_rolls_back_all_side_effects():
    engine = Engine(capacity={"cpu": 1})
    commands = [{"action": "submit", "workflow": "new", "jobs": [job("a")]},
                {"action": "cancel", "workflow": "missing", "job": "x"}]
    unchanged(engine, "NOT_FOUND", lambda: engine.apply(commands, 5))
    assert engine.snapshot()["next_order"] == 0 and engine.events()["events"] == []
    result = engine.apply([{"action": "submit", "workflow": "new", "jobs": [job("a"), job("b")]},
                           {"action": "cancel", "workflow": "new", "job": "b"}], 5)
    assert result[0]["jobs"] == ["a", "b"] and result[1]["status"] == "cancelled"
    assert engine.claim("w", 5)[0]["job"] == "a"


def g04_dependencies_require_success_not_any_terminal_state():
    engine = Engine(capacity={"cpu": 2})
    engine.submit("f", [job("bad"), job("child", ["bad"]), job("free")])
    claims = engine.claim("w", 0, limit=2)
    engine.fail(claims[0]["token"], "fatal", 1)
    engine.complete(claims[1]["token"], "ok", 1)
    assert engine.claim("w", 1, limit=2) == []
    assert engine.explain("f", "child")["depends_on"] == ["bad"]
    engine.submit("c", [job("cancelled"), job("child", ["cancelled"])], now=1)
    engine.cancel("c", "cancelled", 1)
    assert engine.claim("w", 1) == []


def g05_retry_delays_scale_with_attempt_and_release_resources():
    engine, first = one(max_attempts=3, retry_delay=3)
    receipt = engine.fail(first["token"], {"why": "temporary"}, 1)
    assert receipt["status"] == "pending" and receipt["available_at"] == 4
    assert engine.resources()["used"] == {"cpu": 0}
    assert engine.claim("worker", 3) == []
    second = engine.claim("worker", 4)[0]
    assert second["attempt"] == 2 and second["token"] != first["token"]
    receipt2 = engine.fail(second["token"], "again", 5)
    assert receipt2["available_at"] == 11
    assert engine.claim("worker", 10) == []
    third = engine.claim("worker", 11)[0]
    final = engine.fail(third["token"], "last", 12)
    assert final["status"] == "failed" and final["attempts"] == 3
    assert engine.claim("worker", 20) == []


def g06_outcome_replay_returns_original_receipt_without_new_effects():
    engine, first = one(max_attempts=2)
    failure = engine.fail(first["token"], {"code": "retry"}, 1)
    second = engine.claim("worker", 2)[0]
    before = engine.snapshot()
    assert engine.fail(first["token"], {"code": "retry"}, 0) == failure
    assert engine.snapshot() == before
    unchanged(engine, "OUTCOME_MISMATCH", lambda: engine.complete(first["token"], "different", 3))
    result = {"nested": [1, 2]}
    completed = engine.complete(second["token"], result, 3)
    result["nested"].clear()
    completed["result"]["nested"].append(99)
    before = engine.snapshot()
    replay = engine.complete(second["token"], {"nested": [1, 2]}, 0)
    assert replay["result"] == {"nested": [1, 2]} and engine.snapshot() == before
    unchanged(engine, "OUTCOME_MISMATCH", lambda: engine.complete(second["token"], {"nested": [True, 2]}, 3))
    unchanged(engine, "OUTCOME_MISMATCH", lambda: engine.fail(second["token"], "bad", 3))


def g07_resource_accounting_and_pending_cancel_compatibility():
    engine = Engine(capacity={"cpu": 2, "gpu": 1})
    engine.submit("f", [job("a", resources={"cpu": 2, "gpu": 1}), job("b"), job("c")])
    lease = engine.claim("w", 0)[0]
    unchanged(engine, "RUNNING", lambda: engine.cancel("f", "a", 1))
    engine.cancel("f", "b", 1)
    assert engine.resources()["available"] == {"cpu": 0, "gpu": 0}
    engine.complete(lease["token"], True, 2)
    assert engine.resources()["available"] == {"cpu": 2, "gpu": 1}
    assert engine.claim("w", 2)[0]["job"] == "c"
    before_count = len(engine.events()["events"])
    assert engine.cancel("f", "b", 2)["status"] == "cancelled"
    assert len(engine.events()["events"]) == before_count


def g08_token_identity_and_serial_persist_across_restart():
    engine = Engine(capacity={"cpu": 2})
    engine.submit("a/b", [job("c")])
    engine.submit("a", [job("b/c")])
    leases = engine.claim("w", 0, limit=2)
    assert leases[0]["token"] != leases[1]["token"]
    engine = Engine(snapshot=engine.snapshot())
    for lease in leases:
        engine.complete(lease["token"], lease["workflow"], 1)
    engine.submit("next", [job("x")], 2)
    lease = engine.claim("w", 2)[0]
    assert lease["token"] not in [row["token"] for row in leases]
    unchanged(engine, "TOKEN", lambda: engine.complete("not-a-token", 1, 2))
    assert engine.get_job("a/b", "c")["result"] == "a/b"
    assert engine.get_job("a", "b/c")["result"] == "a"


def g09_clock_and_validation_errors_leave_state_unchanged():
    engine, lease = one()
    engine.claim("idle", 5)
    unchanged(engine, "CLOCK", lambda: engine.complete(lease["token"], "late clock", 4))
    unchanged(engine, "INVALID", lambda: engine.claim("worker", True))
    unchanged(engine, "INVALID", lambda: engine.claim("worker", 5, limit=0))
    unchanged(engine, "INVALID", lambda: engine.submit("x", [job("x", payload=float("inf"))], 5))
    unchanged(engine, "INVALID", lambda: engine.complete(lease["token"], {"bad": b"bytes"}, 5))
    assert engine.get_job("flow", "a")["status"] == "running"


def g10_audit_pagination_and_projection_are_isolated():
    engine, lease = one()
    engine.complete(lease["token"], "done", 1)
    first = engine.events(limit=2)
    assert first["cursor"] == 2 and first["has_more"] and len(first["events"]) == 2
    second = engine.events(first["cursor"], 2)
    assert second["cursor"] == 3 and not second["has_more"]
    assert [row["type"] for row in first["events"] + second["events"]] == ["submitted", "claimed", "succeeded"]
    first["events"][1]["details"]["worker"] = "corrupt"
    view = engine.get_job("flow", "a")
    view["payload"] = {"corrupt": 1}
    assert engine.events()["events"][1]["details"]["worker"] == "worker"
    assert engine.get_job("flow", "a")["payload"] is None
    unchanged(engine, "CURSOR", lambda: engine.events(since=4))


def g11_snapshot_legacy_roundtrip_and_invalid_shape():
    engine, lease = one(max_attempts=2)
    engine.fail(lease["token"], "temporary", 1)
    second = engine.claim("w", 2)[0]
    snapshot = legacy_snapshot(engine)
    resumed = Engine(snapshot=snapshot)
    snapshot["workflows"].clear()
    assert resumed.get_job("flow", "a")["status"] == "running"
    resumed.complete(second["token"], {"done": True}, 3)
    assert resumed.fail(lease["token"], "temporary", 0)["status"] == "pending"
    broken = resumed.snapshot()
    broken["events"][0]["sequence"] = 9
    expect("SNAPSHOT", lambda: Engine(snapshot=broken))
    expect("SNAPSHOT", lambda: Engine(capacity={"cpu": 9}, snapshot=resumed.snapshot()))


def g12_cli_reports_and_graph_queries_regression():
    from workflowq.cli import run_lines
    from workflowq.graph import layers, upstream
    specifications = [job("b", ["a"]), job("a"), job("c", ["b"]), job("free")]
    assert layers(specifications) == [["a", "free"], ["b"], ["c"]]
    assert upstream(specifications, "c") == ["a", "b"]
    engine = Engine(capacity={"cpu": 2})
    output = io.StringIO()
    request = {"action": "submit", "workflow": "f", "jobs": specifications}
    assert run_lines(engine, io.StringIO(json.dumps(request) + "\n"), output) == 0
    assert json.loads(output.getvalue())["ok"]
    report = engine.workflow_report("f")
    assert report["ready"] == ["a", "free"]
    lease = engine.claim("w", 0)[0]
    engine.complete(lease["token"], {"x": [1]}, 1)
    assert engine.outcome_history("f", "a")[0]["kind"] == "complete"
    assert engine.summary()["states"]["succeeded"] == 1


def g13_deadlines_are_explicit_and_never_reconciled_implicitly():
    engine, lease = one()
    assert lease["expires_at"] == 30
    unchanged(engine, "EXPIRED", lambda: engine.complete(lease["token"], "too late", 30))
    assert engine.get_job("flow", "a")["status"] == "running"
    assert engine.resources()["used"] == {"cpu": 1}
    assert engine.claim("idle", 30) == []
    result = engine.reconcile(30)
    assert result[0]["status"] == "failed"
    assert engine.resources()["used"] == {"cpu": 0}


def g14_renewal_is_owned_monotone_and_boundary_checked():
    engine, lease = one()
    unchanged(engine, "OWNER", lambda: engine.renew(lease["token"], "intruder", 1, 60))
    result = engine.renew(lease["token"], "worker", 1, 60)
    assert result["expires_at"] == 61
    count = len(engine.events()["events"])
    again = engine.renew(lease["token"], "worker", 2, 1)
    assert again["expires_at"] == 61 and len(engine.events()["events"]) == count
    before = engine.snapshot()
    assert engine.renew(lease["token"], "worker", 2, 1) == again
    assert engine.snapshot() == before
    unchanged(engine, "EXPIRED", lambda: engine.renew(lease["token"], "worker", 61, 100))
    assert engine.reconcile(60) == []
    assert engine.reconcile(61)[0]["status"] == "failed"


def g15_expiry_retries_from_deadline_and_fences_old_attempt():
    engine = Engine(capacity={"cpu": 1})
    engine.submit("f", [job("a", max_attempts=3, retry_delay=4)])
    first = engine.claim("w", 0, lease_for=5)[0]
    result = engine.reconcile(20)
    assert result[0]["available_at"] == 9 and result[0]["attempt"] == 1
    second = engine.claim("w", 20, lease_for=7)[0]
    assert second["attempt"] == 2
    unchanged(engine, "STALE_TOKEN", lambda: engine.complete(first["token"], "stale", 20))
    unchanged(engine, "STALE_TOKEN", lambda: engine.fail(first["token"], "stale", 20))
    unchanged(engine, "STALE_TOKEN", lambda: engine.renew(first["token"], "w", 20, 5))
    expired = engine.reconcile(27)[0]
    assert expired["available_at"] == 35
    assert engine.claim("w", 34) == []
    third = engine.claim("w", 35)[0]
    assert third["attempt"] == 3


def g16_expiry_exhaustion_blocks_dependents_and_preserves_attempt_count():
    engine = Engine(capacity={"cpu": 1})
    engine.submit("f", [job("a"), job("child", ["a"])])
    lease = engine.claim("w", 0, lease_for=2)[0]
    assert engine.reconcile(2)[0]["status"] == "failed"
    row = engine.get_job("f", "a")
    assert row["attempts"] == 1 and row["last_error"] == {"code": "LEASE_EXPIRED"}
    assert engine.claim("w", 20) == []
    assert engine.get_job("f", "child")["status"] == "pending"
    assert engine.outcome_history("f", "a")[0]["kind"] == "stale"


def g17_reconciliation_orders_deadlines_then_submission():
    engine = Engine(capacity={"cpu": 4})
    engine.submit("f", [job("late", priority=3), job("z-first", priority=2), job("a-second", priority=1)])
    late = engine.claim("w", 0, lease_for=9)[0]
    early = engine.claim("w", 0, limit=2, lease_for=5)
    result = engine.reconcile(10)
    assert [row["job"] for row in result] == ["z-first", "a-second", "late"]
    events = [row for row in engine.events()["events"] if row["type"] == "lease_expired"]
    assert [row["details"]["deadline"] for row in events] == [5, 5, 9]
    assert all(row["at"] == 10 for row in events)
    before = engine.snapshot()
    assert engine.reconcile(10) == [] and engine.snapshot() == before


def g18_cascade_cancels_transitive_jobs_in_topological_order():
    engine = Engine(capacity={"cpu": 3})
    engine.submit("f", [job("leaf", ["middle"]), job("root"), job("middle", ["root"]), job("other")])
    leases = engine.claim("w", 0, limit=2)
    root = next(row for row in leases if row["job"] == "root")
    other = next(row for row in leases if row["job"] == "other")
    result = engine.cancel("f", "root", 1, cascade=True)
    assert result == {"workflow": "f", "cancelled": ["root", "middle", "leaf"]}
    assert engine.resources()["used"] == {"cpu": 1}
    unchanged(engine, "STALE_TOKEN", lambda: engine.complete(root["token"], "late", 1))
    assert engine.get_job("f", "other")["status"] == "running"
    engine.complete(other["token"], "good", 2)
    assert engine.resources()["used"] == {"cpu": 0}


def g19_cascade_preserves_terminal_receipts_and_other_workflows():
    engine = Engine(capacity={"cpu": 2})
    engine.submit("f", [job("root"), job("child", ["root"])])
    first = engine.claim("w", 0)[0]
    receipt = engine.complete(first["token"], {"x": 1}, 1)
    child = engine.claim("w", 1)[0]
    engine.submit("g", [job("root")], now=1)
    assert engine.cancel("f", "root", 2, cascade=True)["cancelled"] == ["child"]
    assert engine.complete(first["token"], {"x": 1}, 0) == receipt
    assert engine.get_job("f", "root")["status"] == "succeeded"
    assert engine.get_job("g", "root")["status"] == "pending"
    unchanged(engine, "STALE_TOKEN", lambda: engine.fail(child["token"], "late", 2))
    before_events = len(engine.events()["events"])
    assert engine.cancel("f", "root", 2, cascade=True)["cancelled"] == []
    assert len(engine.events()["events"]) == before_events


def g20_admin_batch_rolls_back_cancellation_fences_and_events():
    engine, lease = one()
    commands = [{"action": "cancel", "workflow": "flow", "job": "a", "cascade": True},
                {"action": "submit", "workflow": "flow", "jobs": [job("duplicate")]}]
    unchanged(engine, "DUPLICATE", lambda: engine.apply(commands, 2))
    assert engine.resources()["used"] == {"cpu": 1}
    assert engine.get_job("flow", "a")["active"]["token"] == lease["token"]
    assert engine.complete(lease["token"], "still owned", 3)["status"] == "succeeded"


def g21_legacy_active_attempts_remain_unleased_after_migration():
    engine, lease = one()
    resumed = Engine(snapshot=legacy_snapshot(engine))
    assert resumed.snapshot()["schema"] == 2
    assert resumed.get_job("flow", "a")["active"]["expires_at"] is None
    assert resumed.reconcile(100) == []
    unchanged(resumed, "LEGACY_LEASE", lambda: resumed.renew(lease["token"], "worker", 100, 30))
    resumed.complete(lease["token"], "legacy completion", 100)
    resumed.submit("new", [job("a")], 100)
    new = resumed.claim("worker", 100)[0]
    assert new["expires_at"] == 130 and new["token"] != lease["token"]


def g22_snapshots_retain_renewal_expiry_and_replay_fences():
    engine, lease = one(max_attempts=2, retry_delay=1)
    engine.renew(lease["token"], "worker", 2, 40)
    resumed = Engine(snapshot=engine.snapshot())
    assert resumed.get_job("flow", "a")["active"]["expires_at"] == 42
    assert resumed.reconcile(42)[0]["available_at"] == 43
    resumed = Engine(snapshot=resumed.snapshot())
    unchanged(resumed, "STALE_TOKEN", lambda: resumed.complete(lease["token"], "stale", 42))
    next_lease = resumed.claim("worker", 43)[0]
    receipt = resumed.complete(next_lease["token"], "done", 44)
    resumed = Engine(snapshot=resumed.snapshot())
    before = resumed.snapshot()
    assert resumed.complete(next_lease["token"], "done", 0) == receipt
    assert resumed.snapshot() == before


def g23_invalid_late_commands_never_advance_clock_or_change_ownership():
    engine, lease = one()
    unchanged(engine, "INVALID", lambda: engine.claim("w", 5, lease_for=True))
    unchanged(engine, "INVALID", lambda: engine.renew(lease["token"], "worker", 5, 0))
    unchanged(engine, "INVALID", lambda: engine.reconcile(True))
    unchanged(engine, "INVALID", lambda: engine.cancel("flow", "a", 5, cascade="yes"))
    unchanged(engine, "NOT_FOUND", lambda: engine.cancel("flow", "missing", 5, cascade=True))
    assert engine.snapshot()["clock"] == 0
    assert engine.renew(lease["token"], "worker", 1, 50)["expires_at"] == 51
    unchanged(engine, "CLOCK", lambda: engine.reconcile(0))


def g24_retry_renew_cancel_and_dependency_interaction():
    engine = Engine(capacity={"cpu": 2, "gpu": 1})
    engine.submit("pipeline", [job("root", max_attempts=2, retry_delay=2, resources={"gpu": 1}),
                               job("gpu-child", ["root"], resources={"gpu": 1}),
                               job("cpu-child", ["root"]), job("leaf", ["gpu-child", "cpu-child"])])
    first = engine.claim("w", 0, lease_for=3)[0]
    engine.reconcile(3)
    assert engine.claim("w", 4) == []
    second = engine.claim("w", 5, lease_for=3)[0]
    engine.renew(second["token"], "w", 6, 10)
    engine.complete(second["token"], "ready", 10)
    children = engine.claim("w", 10, limit=2, lease_for=10)
    assert [row["job"] for row in children] == ["gpu-child", "cpu-child"]
    engine.cancel("pipeline", "gpu-child", 11, cascade=True)
    cpu = children[1]
    engine.complete(cpu["token"], "cpu done", 12)
    assert engine.get_job("pipeline", "leaf")["status"] == "cancelled"
    assert engine.get_job("pipeline", "root")["attempts"] == 2
    assert engine.resources()["used"] == {"cpu": 0, "gpu": 0}
    assert engine.claim("w", 12) == []
    unchanged(engine, "STALE_TOKEN", lambda: engine.complete(first["token"], "late", 12))
    assert Engine(snapshot=engine.snapshot()).summary()["states"] == {
        "pending": 0, "running": 0, "succeeded": 2, "failed": 0, "cancelled": 2}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--stage", type=int, choices=[1, 2], default=2)
    args = parser.parse_args(argv)
    root = Path(args.project).resolve()
    if not (root / "workflowq").exists() and (root / "project" / "workflowq").exists():
        root = root / "project"
    sys.path.insert(0, str(root))
    global Engine, WorkflowError
    from workflowq import Engine, WorkflowError
    functions = sorted((name, value) for name, value in globals().items() if name.startswith("g")
                       and name[1:3].isdigit() and callable(value) and
                       (args.stage == 2 or int(name[1:3]) <= 12))
    groups = []
    for name, function in functions:
        try:
            function()
            groups.append({"name": name, "passed": True})
        except Exception as exc:
            groups.append({"name": name, "passed": False, "error": type(exc).__name__ + ": " + str(exc)})
    passed = sum(row["passed"] for row in groups)
    result = {"fully_passing": passed == len(groups), "groups_passed": passed,
              "groups_total": len(groups), "groups": groups}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["fully_passing"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

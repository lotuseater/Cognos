"""Public executable examples for the supplied issue; four named groups."""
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



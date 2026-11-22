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


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--stage", type=int, choices=[1, 2], default=1)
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



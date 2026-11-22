"""Public executable examples for the supplied issue; four named groups."""
import argparse


import copy


import importlib


import io


import json


from pathlib import Path


import sys


def batch(operations, sequence=1, tenant="north", client="tablet"):
    return {"tenant": tenant, "client": client, "sequence": sequence, "operations": operations}


def create(alias="tmp:a", fields=None, links=None):
    value = {"op": "create", "id": alias, "fields": {"title": "A"} if fields is None else fields}
    if links is not None:
        value["links"] = links
    return value


def patch(record="r000001", version=1, values=None, **options):
    value = {"op": "patch", "record": record, "if_version": version,
             "set": {} if values is None else values}
    value.update(options)
    return value


def expect(code, operation):
    try:
        operation()
    except SyncError as exc:
        assert exc.code == code, (exc.code, code, str(exc))
        return exc
    raise AssertionError("expected " + code)


def unchanged(service, code, operation):
    before = service.snapshot()
    error = expect(code, operation)
    assert service.snapshot() == before, "failed operation changed durable state"
    return error


def seed():
    service = SyncService()
    receipt = service.commit(batch([create()]))
    return service, receipt


def legacy_snapshot(service):
    value = service.snapshot()
    value["schema"] = 1
    value.pop("acknowledged", None)
    for tenant in value["tenants"].values():
        tenant.pop("floor", None)
    return value


def g13_compaction_keeps_state_and_expires_receipt_bodies():
    service = SyncService()
    service.commit(batch([create("tmp:a"), create("tmp:b")]))
    service.commit(batch([patch()], 2))
    before = service.list_records("north", include_deleted=True)
    result = service.compact("north", 2)
    assert result == {"floor": 2, "events_removed": 2, "receipts_expired": 1}
    assert service.list_records("north", include_deleted=True) == before
    assert [event["cursor"] for event in service.pull("north", 2)["events"]] == [3]
    receipts = list(service.snapshot()["receipts"].values())
    expired = [row for row in receipts if row.get("expired")]
    assert len(expired) == 1 and "receipt" not in expired[0]


def g16_compaction_boundaries_are_atomic_and_tenant_scoped():
    service = SyncService()
    service.commit(batch([create("tmp:a"), create("tmp:b")]))
    service.commit(batch([create()], tenant="south"))
    unchanged(service, "PARTIAL_BATCH", lambda: service.compact("north", 1))
    unchanged(service, "CURSOR", lambda: service.compact("north", 3))
    unchanged(service, "INVALID", lambda: service.compact("north", True))
    service.compact("north", 2)
    unchanged(service, "CURSOR", lambda: service.compact("north", 0))
    assert service.compact("north", 2) == {"floor": 2, "events_removed": 0, "receipts_expired": 0}
    assert len(service.pull("south")["events"]) == 1


def g19_ack_replay_persists_without_rewriting_twice():
    local = SyncService()
    first = batch([create()])
    local.enqueue(first)
    local.enqueue(batch([patch("tmp:a")], 2))
    receipt = SyncService().commit(first)
    result = local.acknowledge(receipt)
    local = SyncService(local.snapshot())
    before = local.snapshot()
    assert local.acknowledge(receipt) == result
    assert local.snapshot() == before
    unchanged(local, "ACKNOWLEDGED", lambda: local.enqueue(first))
    altered = copy.deepcopy(receipt)
    altered["last_cursor"] += 1
    unchanged(local, "ACK", lambda: local.acknowledge(altered))


def g22_saved_receipt_can_ack_after_server_compaction():
    service = SyncService()
    first = batch([create()])
    service.enqueue(first)
    service.enqueue(batch([patch("tmp:a")], 2))
    receipt = service.commit(first)
    service.compact("north", 1)
    assert service.acknowledge(receipt) == {"removed": True, "rewritten": 1}
    next_batch = service.pending("north")[0]
    receipt2 = service.commit(next_batch)
    assert receipt2["last_cursor"] == 2
    service.acknowledge(receipt2)
    assert service.pull("north", 1)["events"][0]["record"]["version"] == 2
    unchanged(service, "REPLAY_EXPIRED", lambda: service.commit(first))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--stage", type=int, choices=[1, 2], default=2)
    args = parser.parse_args(argv)
    root = Path(args.project).resolve()
    if not (root / "syncdesk").exists() and (root / "project" / "syncdesk").exists():
        root = root / "project"
    sys.path.insert(0, str(root))
    global SyncService, SyncError
    from syncdesk import SyncService, SyncError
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



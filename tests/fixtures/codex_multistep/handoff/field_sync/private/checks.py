"""Controller grader. Expected behavior is declared in the public staged issues."""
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


def g01_ordered_aliases_and_event_images():
    service = SyncService()
    result = service.commit(batch([create("tmp:a", {"x": 1}, ["tmp:b"]),
                                   create("tmp:b", {"x": 2}),
                                   patch("tmp:a", 1, {"x": 3})]))
    assert result["mapping"] == {"tmp:a": "r000001", "tmp:b": "r000002"}
    assert [row["version"] for row in result["changes"]] == [1, 1, 2]
    events = service.pull("north")["events"]
    assert [event["cursor"] for event in events] == [1, 2, 3]
    assert events[0]["record"]["fields"] == {"x": 1}
    assert events[2]["record"]["fields"] == {"x": 3}
    assert service.get_record("north", "r000001")["links"] == ["r000002"]


def g02_atomic_failure_restores_allocator_and_journal():
    service, _ = seed()
    unchanged(service, "VERSION", lambda: service.commit(batch([
        create("tmp:b"), patch("r000001", 9, {"x": 1})], sequence=2)))
    result = service.commit(batch([create("tmp:b")], sequence=2))
    assert result["mapping"] == {"tmp:b": "r000002"}
    assert result["last_cursor"] == 2


def g03_patch_merge_version_and_noop_rules():
    service = SyncService()
    service.commit(batch([create(fields={"keep": 4, "remove": 2, "x": 1})]))
    service.commit(batch([patch(values={"x": 9}, unset=["remove", "absent"])], sequence=2))
    assert service.get_record("north", "r000001")["fields"] == {"keep": 4, "x": 9}
    unchanged(service, "VERSION", lambda: service.commit(batch([patch(version=1)], sequence=3)))
    service.commit(batch([patch(version=2)], sequence=3))
    assert service.get_record("north", "r000001")["version"] == 3
    unchanged(service, "INVALID", lambda: service.commit(batch([
        patch(version=3, values={"x": 3}, unset=["x"])], sequence=4)))


def g04_replay_fingerprint_and_identity_scope():
    service = SyncService()
    value = batch([create(fields={"a": 1, "b": 2})])
    original = service.commit(value)
    before = service.snapshot()
    reordered = batch([create(fields={"b": 2, "a": 1})])
    assert service.commit(reordered) == original
    assert service.snapshot() == before
    original["mapping"]["tmp:a"] = "wrong"
    assert service.commit(value)["mapping"]["tmp:a"] == "r000001"
    unchanged(service, "REPLAY_MISMATCH", lambda: service.commit(batch([create(fields={"a": 3})])))
    assert service.commit(batch([create()], tenant="south"))["last_cursor"] == 1
    assert service.commit(batch([create()], client="phone"))["last_cursor"] == 2


def g05_final_graph_validation_and_transaction_order():
    service = SyncService()
    service.commit(batch([create("tmp:a", links=["tmp:b"]), create("tmp:b")]))
    unchanged(service, "LINK", lambda: service.commit(batch([
        {"op": "delete", "record": "r000002", "if_version": 1}], sequence=2)))
    service.commit(batch([{"op": "delete", "record": "r000002", "if_version": 1},
                          patch("r000001", 1, links=[])], sequence=2))
    assert service.get_record("north", "r000002") is None
    unchanged(service, "LINK", lambda: service.commit(batch([
        patch("r000001", 2, links=["r000001"])], sequence=3)))
    unchanged(service, "ALIAS", lambda: service.commit(batch([
        create("tmp:c"), create("tmp:c")], sequence=3)))


def g06_shape_validation_is_atomic():
    service, _ = seed()
    invalid = [batch([patch(version=True)], 2), batch([create(fields={"_secret": 1})], 2),
               batch([create(fields={"x": float("nan")})], 2),
               batch([create(fields={"x": [1]})], 2), batch([create(links=["bad"])], 2),
               batch([create(links=["r000001", "r000001"])], 2)]
    for value in invalid:
        unchanged(service, "INVALID", lambda value=value: service.commit(value))
    value = batch([create()], 2)
    value["extra"] = 1
    unchanged(service, "INVALID", lambda: service.commit(value))


def g07_pagination_projection_and_read_isolation():
    service = SyncService()
    service.commit(batch([create("tmp:a"), create("tmp:b"), create("tmp:c")]))
    first = service.pull("north", limit=2)
    assert (first["cursor"], first["has_more"], len(first["events"])) == (2, True, 2)
    second = service.pull("north", since=first["cursor"], limit=2)
    assert (second["cursor"], second["has_more"]) == (3, False)
    assert service.pull("south") == {"events": [], "cursor": 0, "has_more": False}
    first["events"][0]["record"]["fields"]["title"] = "corrupt"
    row = service.get_record("north", "r000001")
    row["fields"]["title"] = "also corrupt"
    assert service.get_record("north", "r000001")["fields"]["title"] == "A"
    unchanged(service, "CURSOR", lambda: service.pull("north", since=4))
    unchanged(service, "INVALID", lambda: service.pull("north", limit=True))


def g08_client_sequences_are_contiguous_and_independent():
    service, _ = seed()
    unchanged(service, "SEQUENCE", lambda: service.commit(batch([create()], sequence=3)))
    unchanged(service, "NOT_FOUND", lambda: service.commit(batch([patch("r999999")], sequence=2)))
    service.commit(batch([create()], sequence=2))
    result = service.commit(batch([create()], tenant="north", client="new"))
    assert result["mapping"]["tmp:a"] == "r000003"
    service.commit(batch([create()], tenant="south", client="new"))
    assert len(service.list_records("north")) == 3


def g09_tombstone_restore_retains_content():
    service, _ = seed()
    service.commit(batch([{"op": "delete", "record": "r000001", "if_version": 1}], 2))
    assert service.list_records("north") == []
    row = service.get_record("north", "r000001", include_deleted=True)
    assert row["deleted"] and row["fields"] == {"title": "A"} and row["version"] == 2
    unchanged(service, "DELETED", lambda: service.commit(batch([patch(version=2)], 3)))
    service.commit(batch([{"op": "restore", "record": "r000001", "if_version": 2}], 3))
    assert service.get_record("north", "r000001")["version"] == 3
    unchanged(service, "LIVE", lambda: service.commit(batch([
        {"op": "restore", "record": "r000001", "if_version": 3}], 4)))


def g10_local_outbox_isolated_ordered_and_copied():
    service = SyncService()
    value = batch([create()])
    service.enqueue(value)
    service.enqueue(batch([patch("tmp:a")], 2))
    service.enqueue(batch([create()], tenant="other"))
    service.enqueue(batch([create()], client="aaa"))
    value["operations"][0]["fields"]["title"] = "bad"
    queued = service.pending("north")
    assert [(row["client"], row["sequence"]) for row in queued] == [("aaa", 1), ("tablet", 1), ("tablet", 2)]
    assert service.pending("north", "tablet")[0]["operations"][0]["fields"]["title"] == "A"
    assert service.list_records("north") == [] and service.pull("north")["cursor"] == 0
    unchanged(service, "REPLAY_MISMATCH", lambda: service.enqueue(value))
    queued[1]["operations"].clear()
    assert service.pending("north", "tablet")[0]["operations"]


def g11_snapshot_roundtrip_legacy_replay_and_validation():
    service, receipt = seed()
    service.enqueue(batch([patch()], sequence=2))
    snapshot = legacy_snapshot(service)
    resumed = SyncService(snapshot)
    snapshot["tenants"]["north"]["records"].clear()
    assert resumed.commit(batch([create()])) == receipt
    assert len(resumed.pending("north")) == 1
    assert resumed.get_record("north", "r000001")["fields"] == {"title": "A"}
    broken = resumed.snapshot()
    broken["tenants"]["north"]["events"][0]["cursor"] = 2
    expect("SNAPSHOT", lambda: SyncService(broken))


def g12_cli_exchange_and_reports_regression():
    from syncdesk.cli import run_lines
    from syncdesk.exchange import to_csv, from_csv, to_json_lines, from_json_lines
    from syncdesk.reports import summary, reachable, compare_records
    service = SyncService()
    value = batch([create("tmp:a", {"text": "a,\\nb", "n": None, "bool": False}, ["tmp:b"]),
                   create("tmp:b", {"unicode": "雪"})])
    output = io.StringIO()
    assert run_lines(service, io.StringIO(json.dumps({"action": "commit", "batch": value}) + "\n"), output) == 0
    assert json.loads(output.getvalue())["ok"]
    records = service.list_records("north")
    assert from_csv(to_csv(records)) == records
    assert from_json_lines(to_json_lines(records)) == records
    assert summary(records)["links"] == 1
    assert reachable(records, "r000001") == ["r000001", "r000002"]
    assert compare_records([], records)["created"] == ["r000001", "r000002"]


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


def g14_expired_identity_never_reapplies_after_restart():
    service, _ = seed()
    service.compact("north", 1)
    service = SyncService(service.snapshot())
    error = unchanged(service, "REPLAY_EXPIRED", lambda: service.commit(batch([create()])))
    assert error.details == {"last_cursor": 1}
    unchanged(service, "REPLAY_MISMATCH", lambda: service.commit(batch([create(fields={"x": 1})])))
    result = service.commit(batch([create()], 2))
    assert result["mapping"] == {"tmp:a": "r000002"} and result["last_cursor"] == 2


def g15_reset_bootstrap_and_resume():
    service, _ = seed()
    service.commit(batch([{"op": "delete", "record": "r000001", "if_version": 1}], 2))
    service.compact("north", 1)
    error = unchanged(service, "RESET_REQUIRED", lambda: service.pull("north", 0))
    assert error.details == {"floor": 1, "cursor": 2}
    snapshot = service.bootstrap("north")
    assert snapshot["cursor"] == 2 and snapshot["floor"] == 1
    assert snapshot["records"][0]["deleted"]
    assert service.pull("north", snapshot["cursor"])["events"] == []
    service.commit(batch([create()], 3))
    assert service.pull("north", snapshot["cursor"])["cursor"] == 3
    snapshot["records"][0]["fields"].clear()
    assert service.bootstrap("north")["records"][0]["fields"] == {"title": "A"}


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


def g17_ack_rewrites_only_scoped_unshadowed_references():
    local = SyncService()
    first = batch([create()])
    second = batch([patch("tmp:a", values={"literal": "tmp:a"}, links=["tmp:a"])], 2)
    shadow = batch([create("tmp:a"), patch("tmp:a")], 3)
    local.enqueue(first)
    local.enqueue(second)
    local.enqueue(shadow)
    local.enqueue(batch([patch("tmp:a")], 2, client="other"))
    local.enqueue(batch([patch("tmp:a")], 2, tenant="other"))
    receipt = SyncService().commit(first)
    assert local.acknowledge(receipt) == {"removed": True, "rewritten": 1}
    rewritten, preserved = local.pending("north", "tablet")
    assert rewritten["operations"][0]["record"] == "r000001"
    assert rewritten["operations"][0]["links"] == ["r000001"]
    assert rewritten["operations"][0]["set"] == {"literal": "tmp:a"}
    assert preserved == shadow
    assert local.pending("north", "other")[0]["operations"][0]["record"] == "tmp:a"
    assert local.pending("other")[0]["operations"][0]["record"] == "tmp:a"
    assert local.list_records("north") == []


def g18_ack_invalid_receipt_and_order_roll_back():
    local = SyncService()
    first = batch([create()])
    second = batch([create("tmp:b")], 2)
    local.enqueue(first)
    local.enqueue(second)
    remote = SyncService()
    receipt1 = remote.commit(first)
    receipt2 = remote.commit(second)
    unchanged(local, "ACK_ORDER", lambda: local.acknowledge(receipt2))
    broken = copy.deepcopy(receipt1)
    broken["mapping"]["tmp:a"] = "tmp:bad"
    unchanged(local, "ACK", lambda: local.acknowledge(broken))
    broken = copy.deepcopy(receipt1)
    broken["fingerprint"] = "wrong"
    unchanged(local, "ACK", lambda: local.acknowledge(broken))
    assert local.acknowledge(receipt1)["removed"]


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


def g20_outbox_chain_can_commit_after_reference_rewrite():
    local = SyncService()
    remote = SyncService()
    local.enqueue(batch([create(fields={"keep": 1})]))
    local.enqueue(batch([patch("tmp:a", 1, {"x": 2})], 2))
    local.enqueue(batch([patch("tmp:a", 2, {"y": 3})], 3))
    for sequence in (1, 2, 3):
        item = local.pending("north", "tablet")[0]
        assert item["sequence"] == sequence
        receipt = remote.commit(item)
        local.acknowledge(receipt)
    assert local.pending("north") == []
    assert remote.get_record("north", "r000001")["fields"] == {"keep": 1, "x": 2, "y": 3}
    assert remote.get_record("north", "r000001")["version"] == 3


def g21_migrate_stage1_snapshot_then_use_new_operations():
    service, receipt = seed()
    service.enqueue(batch([create()], sequence=1, client="queued"))
    migrated = SyncService(legacy_snapshot(service))
    assert migrated.snapshot()["schema"] == 2
    assert migrated.bootstrap("north")["floor"] == 0
    assert migrated.commit(batch([create()])) == receipt
    queued = migrated.pending("north")[0]
    result = migrated.commit(queued)
    assert result["mapping"]["tmp:a"] == "r000002"
    migrated.acknowledge(result)
    assert migrated.compact("north", 2)["events_removed"] == 2
    assert SyncService(migrated.snapshot()).bootstrap("north")["cursor"] == 2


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


def g23_collision_safe_tenant_and_client_identifiers():
    service = SyncService()
    inputs = [batch([create()], tenant="a/b", client="c"),
              batch([create()], tenant="a", client="b/c"),
              batch([create()], tenant="a:b", client="c"),
              batch([create()], tenant="a", client="b:c")]
    for value in inputs:
        service.enqueue(value)
        receipt = service.commit(value)
        service.acknowledge(receipt)
    assert len(service.snapshot()["receipts"]) == 4
    assert len(service.snapshot()["acknowledged"]) == 4
    service.compact("a/b", 1)
    assert service.commit(inputs[1])["tenant"] == "a"
    assert service.pending("a") == []


def g24_retention_restart_and_failed_graph_interaction():
    service = SyncService()
    first = batch([create("tmp:a", {"keep": 7}, ["tmp:b"]), create("tmp:b", {"x": 2})])
    service.enqueue(first)
    receipt = service.commit(first)
    service.acknowledge(receipt)
    service.compact("north", 2)
    service = SyncService(service.snapshot())
    unchanged(service, "LINK", lambda: service.commit(batch([
        {"op": "delete", "record": "r000002", "if_version": 1}], 2)))
    second = batch([patch("r000001", 1, {"done": True}, links=[]),
                    {"op": "delete", "record": "r000002", "if_version": 1}], 2)
    service.enqueue(second)
    result = service.commit(second)
    service.acknowledge(result)
    unchanged(service, "PARTIAL_BATCH", lambda: service.compact("north", 3))
    service.compact("north", 4)
    resumed = SyncService(service.snapshot())
    assert resumed.bootstrap("north")["records"][0]["fields"] == {"keep": 7, "done": True}
    assert resumed.pending("north") == [] and resumed.pull("north", 4)["events"] == []
    unchanged(resumed, "REPLAY_EXPIRED", lambda: resumed.commit(second))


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

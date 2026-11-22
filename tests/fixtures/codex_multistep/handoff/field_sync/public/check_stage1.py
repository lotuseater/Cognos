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


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--stage", type=int, choices=[1, 2], default=1)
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



"""Controller-only deterministic fixture authoring; never run model solvers."""
from pathlib import Path
import ast
import copy
import json
import shutil
import textwrap

BASE = Path(__file__).resolve().parents[1] / "field_sync"
MODULES = {}


def module(name, text):
    MODULES[name] = textwrap.dedent(text).lstrip()


module("__init__.py", '''
"""Field Sync's public, in-memory replication API."""
from .errors import SyncError
from .service import SyncService

__all__ = ["SyncError", "SyncService"]
''')

module("errors.py", '''
"""Errors have stable machine codes; messages are for humans."""
import copy


class SyncError(ValueError):
    def __init__(self, code, message, details=None):
        self.code = code
        self.details = copy.deepcopy(details or {})
        super().__init__(message)

    def as_dict(self):
        return {"code": self.code, "message": str(self), "details": self.details}


def require(condition, code, message, details=None):
    if not condition:
        raise SyncError(code, message, details)
''')

module("codec.py", '''
"""JSON boundary validation and collision-free identities."""
import copy
import hashlib
import json
import math

from .errors import require


def clone(value):
    return copy.deepcopy(value)


def integer(value, name, minimum=0):
    require(type(value) is int and value >= minimum, "INVALID", name + " must be an integer")
    return value


def text(value, name):
    require(isinstance(value, str) and bool(value) and len(value) <= 120,
            "INVALID", name + " must be nonempty text of at most 120 characters")
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def identity(tenant, client, sequence):
    return canonical([tenant, client, sequence])


def client_key(tenant, client):
    return canonical([tenant, client])


def server_id(value):
    return isinstance(value, str) and len(value) >= 7 and value[0] == "r" and value[1:].isdigit()


def alias(value):
    return isinstance(value, str) and value.startswith("tmp:") and len(value) > 4


def scalar(value):
    return value is None or type(value) in (str, bool, int) or (
        type(value) is float and math.isfinite(value))


def fields(value):
    require(isinstance(value, dict), "INVALID", "fields must be an object")
    for key, item in value.items():
        require(isinstance(key, str) and key and not key.startswith("_"),
                "INVALID", "field names must be public nonempty strings")
        require(scalar(item), "INVALID", "field values must be JSON scalars")
    return clone(value)


def references(value):
    require(isinstance(value, list), "INVALID", "links must be a list")
    for item in value:
        require(server_id(item) or alias(item), "INVALID", "invalid record reference")
    require(len(value) == len(set(value)), "INVALID", "links must be unique")
    return list(value)


def envelope(batch):
    require(isinstance(batch, dict), "INVALID", "batch must be an object")
    require(set(batch) == {"tenant", "client", "sequence", "operations"},
            "INVALID", "batch has unexpected or missing members")
    text(batch["tenant"], "tenant")
    text(batch["client"], "client")
    integer(batch["sequence"], "sequence", 1)
    require(isinstance(batch["operations"], list) and bool(batch["operations"]),
            "INVALID", "operations must be a nonempty list")
    require(len(batch["operations"]) <= 100, "INVALID", "at most 100 operations")
    for operation in batch["operations"]:
        validate_operation(operation)
    return clone(batch)


def validate_operation(operation):
    require(isinstance(operation, dict), "INVALID", "operation must be an object")
    kind = operation.get("op")
    if kind == "create":
        require(set(operation) <= {"op", "id", "fields", "links"} and
                {"op", "id", "fields"} <= set(operation), "INVALID", "invalid create shape")
        require(alias(operation["id"]), "INVALID", "create needs a temporary id")
        fields(operation["fields"])
        references(operation.get("links", []))
        return
    require(kind in {"patch", "delete", "restore"}, "INVALID", "unknown operation")
    required = {"op", "record", "if_version"}
    allowed = required | ({"set", "unset", "links"} if kind == "patch" else set())
    require(required <= set(operation) <= allowed, "INVALID", "invalid operation shape")
    require(server_id(operation["record"]) or alias(operation["record"]),
            "INVALID", "invalid record reference")
    integer(operation["if_version"], "if_version", 1)
    if kind == "patch":
        values = fields(operation.get("set", {}))
        unset = operation.get("unset", [])
        require(isinstance(unset, list) and all(isinstance(x, str) and x and
                not x.startswith("_") for x in unset), "INVALID", "invalid unset list")
        require(len(set(unset)) == len(unset), "INVALID", "duplicate unset field")
        require(not set(values).intersection(unset), "INVALID", "set and unset overlap")
        if "links" in operation:
            references(operation["links"])
''')

module("model.py", '''
"""State construction and invariants, independent of transport."""
from .codec import clone, server_id
from .errors import require


def empty_state():
    return {"schema": 2, "tenants": {}, "sequences": {}, "receipts": {},
            "outbox": {}, "acknowledged": {}}


def new_tenant():
    return {"next_id": 1, "cursor": 0, "floor": 0, "records": {}, "events": []}


def tenant_state(state, tenant, create=False):
    if tenant not in state["tenants"] and create:
        state["tenants"][tenant] = new_tenant()
    return state["tenants"].get(tenant, new_tenant())


def allocate(tenant):
    result = "r" + str(tenant["next_id"]).zfill(6)
    tenant["next_id"] += 1
    return result


def live_links(tenant):
    records = tenant["records"]
    for record in records.values():
        if record["deleted"]:
            continue
        for target in record["links"]:
            require(target != record["id"], "LINK", "self-links are forbidden")
            require(target in records and not records[target]["deleted"],
                    "LINK", "a live record must reference live records in its tenant")


def validate_state(state):
    require(isinstance(state, dict), "SNAPSHOT", "snapshot must be an object")
    required = {"schema", "tenants", "sequences", "receipts", "outbox", "acknowledged"}
    require(set(state) == required, "SNAPSHOT", "snapshot has unexpected or missing members")
    require(state["schema"] == 2, "SNAPSHOT", "unsupported snapshot schema")
    for name in required - {"schema"}:
        require(isinstance(state[name], dict), "SNAPSHOT", name + " must be an object")
    for tenant in state["tenants"].values():
        require(type(tenant["cursor"]) is int and 0 <= tenant["floor"] <= tenant["cursor"],
                "SNAPSHOT", "invalid cursor bounds")
        require(type(tenant["next_id"]) is int and tenant["next_id"] >= 1,
                "SNAPSHOT", "invalid allocator")
        prior = tenant["floor"]
        for event in tenant["events"]:
            require(event["cursor"] == prior + 1, "SNAPSHOT", "events are not contiguous")
            prior = event["cursor"]
        require(prior == tenant["cursor"], "SNAPSHOT", "journal does not reach cursor")
        for key, record in tenant["records"].items():
            require(key == record["id"] and server_id(key), "SNAPSHOT", "record identity mismatch")
            require(type(record["version"]) is int and record["version"] >= 1,
                    "SNAPSHOT", "invalid record version")
            require(type(record["deleted"]) is bool, "SNAPSHOT", "invalid deletion marker")
        live_links(tenant)
    return clone(state)


def projection(record):
    return clone({"id": record["id"], "version": record["version"],
                  "deleted": record["deleted"], "fields": record["fields"],
                  "links": record["links"]})
''')

module("records.py", '''
"""Ordered record mutations. A caller owns the surrounding transaction."""
from .codec import clone
from .errors import require
from .model import allocate, projection


def reserve_aliases(tenant, operations):
    mapping = {}
    for operation in operations:
        if operation["op"] == "create":
            alias = operation["id"]
            require(alias not in mapping, "ALIAS", "temporary id is created twice")
            mapping[alias] = allocate(tenant)
    return mapping


def resolve(reference, mapping):
    if reference.startswith("tmp:"):
        require(reference in mapping, "ALIAS", "unknown temporary id")
        return mapping[reference]
    return reference


def resolved_links(values, mapping):
    links = [resolve(value, mapping) for value in values]
    require(len(links) == len(set(links)), "LINK", "aliases collapse duplicate links")
    return links


def existing(tenant, reference, mapping, version):
    key = resolve(reference, mapping)
    require(key in tenant["records"], "NOT_FOUND", "record does not exist")
    record = tenant["records"][key]
    require(record["version"] == version, "VERSION", "optimistic version mismatch",
            {"record": key, "actual": record["version"]})
    return record


def apply_operation(tenant, operation, mapping):
    kind = operation["op"]
    if kind == "create":
        key = mapping[operation["id"]]
        record = {"id": key, "version": 1, "deleted": False,
                  "fields": clone(operation["fields"]),
                  "links": resolved_links(operation.get("links", []), mapping)}
        tenant["records"][key] = record
        return projection(record)
    record = existing(tenant, operation["record"], mapping, operation["if_version"])
    if kind == "restore":
        require(record["deleted"], "LIVE", "only deleted records can be restored")
        record["deleted"] = False
    else:
        require(not record["deleted"], "DELETED", "record is deleted")
        if kind == "delete":
            record["deleted"] = True
        else:
            values = clone(record["fields"])
            values.update(clone(operation.get("set", {})))
            for name in operation.get("unset", []):
                values.pop(name, None)
            record["fields"] = values
            if "links" in operation:
                record["links"] = resolved_links(operation["links"], mapping)
    record["version"] += 1
    return projection(record)
''')

module("journal.py", '''
"""Receipt identity, event pagination, and retention boundaries."""
from .codec import clone, identity, integer
from .errors import SyncError, require
from .model import tenant_state


def replay(state, batch, digest):
    key = identity(batch["tenant"], batch["client"], batch["sequence"])
    prior = state["receipts"].get(key)
    if prior is None:
        return None
    require(prior["fingerprint"] == digest, "REPLAY_MISMATCH",
            "identity was already used with a different batch")
    if prior.get("expired", False):
        raise SyncError("REPLAY_EXPIRED", "receipt body was compacted",
                        {"last_cursor": prior["last_cursor"]})
    return clone(prior["receipt"])


def append_event(tenant, batch, record):
    tenant["cursor"] += 1
    event = {"cursor": tenant["cursor"], "client": batch["client"],
             "sequence": batch["sequence"], "record": clone(record)}
    tenant["events"].append(event)
    return {"record": record["id"], "version": record["version"],
            "deleted": record["deleted"], "cursor": event["cursor"]}


def save_receipt(state, batch, digest, mapping, changes):
    tenant = tenant_state(state, batch["tenant"])
    receipt = {"tenant": batch["tenant"], "client": batch["client"],
               "sequence": batch["sequence"], "fingerprint": digest,
               "mapping": clone(mapping), "changes": clone(changes),
               "last_cursor": tenant["cursor"]}
    key = identity(batch["tenant"], batch["client"], batch["sequence"])
    state["receipts"][key] = {"tenant": batch["tenant"], "fingerprint": digest,
                              "first_cursor": changes[0]["cursor"],
                              "last_cursor": tenant["cursor"], "receipt": clone(receipt)}
    return receipt


def pull(state, tenant_name, since=0, limit=100):
    integer(since, "since")
    integer(limit, "limit", 1)
    require(limit <= 1000, "INVALID", "limit exceeds 1000")
    tenant = tenant_state(state, tenant_name)
    require(since <= tenant["cursor"], "CURSOR", "cursor is ahead of this tenant")
    require(since >= tenant.get("floor", 0), "RESET_REQUIRED", "cursor has been compacted",
            {"floor": tenant.get("floor", 0), "cursor": tenant["cursor"]})
    remaining = [event for event in tenant["events"] if event["cursor"] > since]
    page = remaining[:limit]
    return {"events": clone(page), "cursor": page[-1]["cursor"] if page else since,
            "has_more": len(remaining) > len(page)}


def compact(state, tenant_name, through):
    integer(through, "through")
    tenant = tenant_state(state, tenant_name, create=True)
    require(tenant["floor"] <= through <= tenant["cursor"], "CURSOR", "invalid retention boundary")
    for receipt in state["receipts"].values():
        if receipt["tenant"] == tenant_name:
            require(not (receipt["first_cursor"] <= through < receipt["last_cursor"]),
                    "PARTIAL_BATCH", "cannot compact part of a batch")
    retained = [event for event in tenant["events"] if event["cursor"] > through]
    removed = len(tenant["events"]) - len(retained)
    tenant["events"] = retained
    tenant["floor"] = through
    expired = 0
    for receipt in state["receipts"].values():
        if receipt["tenant"] == tenant_name and receipt["last_cursor"] <= through:
            if "receipt" in receipt:
                del receipt["receipt"]
                receipt["expired"] = True
                expired += 1
    return {"floor": through, "events_removed": removed, "receipts_expired": expired}
''')

module("outbox.py", '''
"""A local queue is deliberately separate from committed server state."""
from .codec import clone, envelope, fingerprint, identity, server_id
from .errors import require


def enqueue(state, batch):
    batch = envelope(batch)
    key = identity(batch["tenant"], batch["client"], batch["sequence"])
    require(key not in state.get("acknowledged", {}), "ACKNOWLEDGED", "batch was acknowledged")
    prior = state["outbox"].get(key)
    if prior is not None:
        require(prior == batch, "REPLAY_MISMATCH", "queued identity has different operations")
    else:
        state["outbox"][key] = clone(batch)
    return clone(state["outbox"][key])


def pending(state, tenant, client=None):
    values = [value for value in state["outbox"].values() if value["tenant"] == tenant and
              (client is None or value["client"] == client)]
    return clone(sorted(values, key=lambda value: (value["client"], value["sequence"])))


def validate_receipt(receipt):
    require(isinstance(receipt, dict), "ACK", "receipt must be an object")
    members = {"tenant", "client", "sequence", "fingerprint", "mapping", "changes", "last_cursor"}
    require(set(receipt) == members, "ACK", "invalid receipt shape")
    require(isinstance(receipt["mapping"], dict), "ACK", "invalid receipt mapping")
    require(isinstance(receipt["changes"], list), "ACK", "invalid receipt changes")
    require(isinstance(receipt["tenant"], str) and isinstance(receipt["client"], str) and
            type(receipt["sequence"]) is int, "ACK", "invalid receipt identity")
    require(type(receipt["last_cursor"]) is int and receipt["last_cursor"] >= 1,
            "ACK", "invalid receipt cursor")


def rewrite_batch(batch, mapping):
    shadowed = {operation["id"] for operation in batch["operations"] if operation["op"] == "create"}
    usable = {key: value for key, value in mapping.items() if key not in shadowed}
    changed = False
    for operation in batch["operations"]:
        if "record" in operation and operation["record"] in usable:
            operation["record"] = usable[operation["record"]]
            changed = True
        if "links" in operation:
            links = [usable.get(value, value) for value in operation["links"]]
            if links != operation["links"]:
                operation["links"] = links
                changed = True
    return changed


def acknowledge(state, receipt):
    validate_receipt(receipt)
    key = identity(receipt["tenant"], receipt["client"], receipt["sequence"])
    receipt_digest = fingerprint(receipt)
    prior = state["acknowledged"].get(key)
    if prior is not None:
        require(prior["fingerprint"] == receipt_digest, "ACK", "acknowledgement changed")
        return clone(prior["result"])
    require(key in state["outbox"], "ACK", "no queued batch has this identity")
    batch = state["outbox"][key]
    require(fingerprint(batch) == receipt["fingerprint"], "ACK", "receipt does not match queued content")
    siblings = pending(state, batch["tenant"], batch["client"])
    require(siblings[0]["sequence"] == batch["sequence"], "ACK_ORDER", "acknowledge the earliest queued batch")
    aliases = {operation["id"] for operation in batch["operations"] if operation["op"] == "create"}
    require(set(receipt["mapping"]) == aliases, "ACK", "receipt mapping differs from created aliases")
    require(all(server_id(value) for value in receipt["mapping"].values()) and
            len(set(receipt["mapping"].values())) == len(receipt["mapping"]),
            "ACK", "receipt mapping must contain unique server ids")
    require(len(receipt["changes"]) == len(batch["operations"]), "ACK", "receipt has wrong change count")
    del state["outbox"][key]
    rewritten = 0
    for other in state["outbox"].values():
        if other["tenant"] == batch["tenant"] and other["client"] == batch["client"]:
            if other["sequence"] > batch["sequence"] and rewrite_batch(other, receipt["mapping"]):
                rewritten += 1
    result = {"removed": True, "rewritten": rewritten}
    state["acknowledged"][key] = {"fingerprint": receipt_digest, "result": clone(result)}
    return result
''')

module("snapshots.py", '''
"""Portable snapshots retain receipt identities and local queue state."""
import json
from pathlib import Path

from .codec import clone
from .errors import SyncError, require
from .model import empty_state, validate_state


def load_snapshot(snapshot=None):
    if snapshot is None:
        return empty_state()
    require(isinstance(snapshot, dict), "SNAPSHOT", "snapshot must be an object")
    value = clone(snapshot)
    require(value.get("schema") in {1, 2}, "SNAPSHOT", "unsupported snapshot schema")
    if value["schema"] == 1:
        value["schema"] = 2
        value.setdefault("acknowledged", {})
        for tenant in value.get("tenants", {}).values():
            tenant.setdefault("floor", 0)
    try:
        return validate_state(value)
    except (KeyError, TypeError) as exc:
        raise SyncError("SNAPSHOT", "malformed snapshot") from exc


def dump_snapshot(state):
    return clone(state)


def read_file(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncError("SNAPSHOT", "cannot read snapshot") from exc
    return load_snapshot(value)


def write_file(path, state):
    destination = Path(path)
    temporary = destination.with_name(destination.name + ".tmp")
    text = json.dumps(dump_snapshot(state), sort_keys=True, indent=2, ensure_ascii=False)
    try:
        temporary.write_text(text + "\\n", encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
''')

module("service.py", '''
"""Transaction boundary for public replication and local-queue operations."""
from . import journal, outbox
from .codec import client_key, clone, envelope, fingerprint, text
from .errors import require
from .model import live_links, projection, tenant_state
from .records import apply_operation, reserve_aliases
from .snapshots import dump_snapshot, load_snapshot


class SyncService:
    def __init__(self, snapshot=None):
        self._state = load_snapshot(snapshot)

    def snapshot(self):
        return dump_snapshot(self._state)

    def commit(self, batch):
        batch = envelope(batch)
        digest = fingerprint(batch)
        previous = journal.replay(self._state, batch, digest)
        if previous is not None:
            return previous
        sequence_key = client_key(batch["tenant"], batch["client"])
        require(batch["sequence"] == self._state["sequences"].get(sequence_key, 0) + 1,
                "SEQUENCE", "new batches must advance this client's sequence by one")
        staged = clone(self._state)
        tenant = tenant_state(staged, batch["tenant"], create=True)
        mapping = reserve_aliases(tenant, batch["operations"])
        changes = []
        for operation in batch["operations"]:
            record = apply_operation(tenant, operation, mapping)
            changes.append(journal.append_event(tenant, batch, record))
        live_links(tenant)
        staged["sequences"][sequence_key] = batch["sequence"]
        receipt = journal.save_receipt(staged, batch, digest, mapping, changes)
        self._state = staged
        return clone(receipt)

    def get_record(self, tenant, record, include_deleted=False):
        text(tenant, "tenant")
        value = tenant_state(self._state, tenant)["records"].get(record)
        if value is None or value["deleted"] and not include_deleted:
            return None
        return projection(value)

    def list_records(self, tenant, include_deleted=False):
        text(tenant, "tenant")
        records = tenant_state(self._state, tenant)["records"]
        return [projection(records[key]) for key in sorted(records)
                if include_deleted or not records[key]["deleted"]]

    def pull(self, tenant, since=0, limit=100):
        text(tenant, "tenant")
        return journal.pull(self._state, tenant, since, limit)

    def enqueue(self, batch):
        staged = clone(self._state)
        result = outbox.enqueue(staged, batch)
        self._state = staged
        return result

    def pending(self, tenant, client=None):
        text(tenant, "tenant")
        if client is not None:
            text(client, "client")
        return outbox.pending(self._state, tenant, client)

    def compact(self, tenant, through):
        text(tenant, "tenant")
        staged = clone(self._state)
        result = journal.compact(staged, tenant, through)
        self._state = staged
        return result

    def bootstrap(self, tenant):
        text(tenant, "tenant")
        data = tenant_state(self._state, tenant)
        return {"tenant": tenant, "cursor": data["cursor"], "floor": data["floor"],
                "records": self.list_records(tenant, include_deleted=True)}

    def acknowledge(self, receipt):
        staged = clone(self._state)
        result = outbox.acknowledge(staged, clone(receipt))
        self._state = staged
        return clone(result)
''')

module("cli.py", '''
"""Line-oriented local adapter. It never opens a network connection."""
import argparse
import json
import sys

from .errors import SyncError
from .service import SyncService
from .snapshots import read_file, write_file


def dispatch(service, request):
    action = request.get("action")
    if action == "commit":
        return service.commit(request["batch"])
    if action == "enqueue":
        return service.enqueue(request["batch"])
    if action == "pull":
        return service.pull(request["tenant"], request.get("since", 0), request.get("limit", 100))
    if action == "list":
        return service.list_records(request["tenant"], request.get("include_deleted", False))
    if action == "pending":
        return service.pending(request["tenant"], request.get("client"))
    if action == "snapshot":
        return service.snapshot()
    raise SyncError("INVALID", "unknown action")


def run_lines(service, source, destination):
    failures = 0
    for line_number, line in enumerate(source, 1):
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            result = {"ok": True, "result": dispatch(service, request)}
        except SyncError as exc:
            failures += 1
            result = {"ok": False, "error": exc.as_dict()}
        except (KeyError, TypeError, ValueError):
            failures += 1
            result = {"ok": False, "error": {"code": "INVALID", "message": "malformed request"}}
        result["line"] = line_number
        destination.write(json.dumps(result, sort_keys=True, ensure_ascii=False) + "\\n")
        destination.flush()
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay local field-sync commands")
    parser.add_argument("--state", help="load and atomically update this JSON state file")
    args = parser.parse_args(argv)
    service = SyncService()
    if args.state:
        from pathlib import Path
        if Path(args.state).exists():
            service = SyncService(read_file(args.state))
    failures = run_lines(service, sys.stdin, sys.stdout)
    if args.state:
        write_file(args.state, service.snapshot())
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
''')


module("exchange.py", '''
"""Portable CSV exports for operators who do not consume the journal API.

Every cell that can contain a user value is JSON encoded. This avoids
silently converting a string such as ``001`` into a number or confusing
the literal string ``null`` with a missing field. The reader validates an
entire document before returning any rows to its caller.
"""
import csv
import io
import json

from .codec import clone, fields, integer, references, server_id
from .errors import SyncError, require


COLUMNS = ("id", "version", "deleted", "fields", "links")


def validate_record(record):
    require(isinstance(record, dict) and set(record) == set(COLUMNS),
            "EXPORT", "export row has an unexpected shape")
    require(server_id(record["id"]), "EXPORT", "export row needs a server id")
    integer(record["version"], "version", 1)
    require(type(record["deleted"]) is bool, "EXPORT", "deleted must be a boolean")
    fields(record["fields"])
    references(record["links"])
    require(all(server_id(link) for link in record["links"]), "EXPORT", "unresolved export link")
    return clone(record)


def encode_cell(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def decode_cell(value):
    try:
        return json.loads(value)
    except (TypeError, ValueError) as exc:
        raise SyncError("EXPORT", "export cell is not JSON") from exc


def to_csv(records):
    rows = [validate_record(record) for record in records]
    ids = [record["id"] for record in rows]
    require(len(ids) == len(set(ids)), "EXPORT", "duplicate exported identity")
    destination = io.StringIO(newline="")
    writer = csv.DictWriter(destination, fieldnames=COLUMNS, lineterminator="\\n")
    writer.writeheader()
    for record in rows:
        writer.writerow({column: encode_cell(record[column]) for column in COLUMNS})
    return destination.getvalue()


def from_csv(document):
    require(isinstance(document, str), "EXPORT", "CSV document must be text")
    reader = csv.DictReader(io.StringIO(document, newline=""))
    require(tuple(reader.fieldnames or ()) == COLUMNS, "EXPORT", "unexpected CSV columns")
    records = []
    seen = set()
    for row in reader:
        require(set(row) == set(COLUMNS) and all(value is not None for value in row.values()),
                "EXPORT", "malformed CSV row")
        record = validate_record({column: decode_cell(row[column]) for column in COLUMNS})
        require(record["id"] not in seen, "EXPORT", "duplicate exported identity")
        seen.add(record["id"])
        records.append(record)
    return records


def to_json_lines(records):
    rows = [validate_record(record) for record in records]
    seen = set()
    for row in rows:
        require(row["id"] not in seen, "EXPORT", "duplicate exported identity")
        seen.add(row["id"])
    return "".join(encode_cell(row) + "\\n" for row in rows)


def from_json_lines(document):
    require(isinstance(document, str), "EXPORT", "JSONL document must be text")
    rows = []
    seen = set()
    for number, line in enumerate(document.splitlines(), 1):
        if not line.strip():
            continue
        row = validate_record(decode_cell(line))
        require(row["id"] not in seen, "EXPORT", "duplicate exported identity",
                {"line": number})
        seen.add(row["id"])
        rows.append(row)
    return rows
''')

module("reports.py", '''
"""Read-only graph and field views used by local support tooling."""
from collections import Counter, deque

from .codec import clone, text
from .errors import require


def index_records(records):
    result = {}
    for record in records:
        require(record["id"] not in result, "REPORT", "duplicate record in report")
        result[record["id"]] = clone(record)
    return result


def summary(records):
    records = list(records)
    live = [record for record in records if not record["deleted"]]
    fields = Counter()
    for record in live:
        fields.update(record["fields"].keys())
    versions = [record["version"] for record in records]
    return {"records": len(records), "live": len(live),
            "deleted": len(records) - len(live),
            "links": sum(len(record["links"]) for record in live),
            "max_version": max(versions, default=0),
            "field_presence": dict(sorted(fields.items()))}


def incoming_links(records, target, include_deleted=False):
    text(target, "target")
    return sorted(record["id"] for record in records
                  if (include_deleted or not record["deleted"]) and target in record["links"])


def reachable(records, start, include_deleted=False):
    indexed = index_records(records)
    require(start in indexed, "REPORT", "start record is absent")
    pending = deque([start])
    visited = set()
    result = []
    while pending:
        key = pending.popleft()
        if key in visited:
            continue
        visited.add(key)
        if key not in indexed:
            continue
        row = indexed[key]
        if row["deleted"] and not include_deleted:
            continue
        result.append(key)
        pending.extend(sorted(row["links"]))
    return result


def select_fields(records, names, include_missing=False):
    require(isinstance(names, list) and all(isinstance(name, str) for name in names),
            "REPORT", "field selection must be a list of names")
    require(len(names) == len(set(names)), "REPORT", "duplicate selected field")
    rows = []
    for record in sorted(records, key=lambda row: row["id"]):
        values = {}
        missing = []
        for name in names:
            if name in record["fields"]:
                values[name] = clone(record["fields"][name])
            elif include_missing:
                missing.append(name)
        rows.append({"id": record["id"], "values": values, "missing": missing})
    return rows


def compare_records(before, after):
    old = index_records(before)
    new = index_records(after)
    created = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = []
    for key in sorted(set(old) & set(new)):
        if old[key] == new[key]:
            continue
        fields = sorted(name for name in set(old[key]["fields"]) | set(new[key]["fields"])
                        if name not in old[key]["fields"] or name not in new[key]["fields"] or
                        old[key]["fields"][name] != new[key]["fields"][name])
        changed.append({"id": key, "from_version": old[key]["version"],
                        "to_version": new[key]["version"], "fields": fields,
                        "links_changed": old[key]["links"] != new[key]["links"],
                        "deletion_changed": old[key]["deleted"] != new[key]["deleted"]})
    return {"created": created, "removed": removed, "changed": changed}
''')


MODULES["reports.py"] += '''

def count_values(records, name, include_deleted=False):
    """Count typed scalar values while distinguishing missing from JSON null."""
    from .codec import canonical
    text(name, "field name")
    values = {}
    missing = 0
    for record in records:
        if record["deleted"] and not include_deleted:
            continue
        if name not in record["fields"]:
            missing += 1
            continue
        value = record["fields"][name]
        key = canonical(value)
        if key not in values:
            values[key] = {"value": clone(value), "count": 0}
        values[key]["count"] += 1
    return {"values": [values[key] for key in sorted(values)], "missing": missing}
'''


def stage1_sources():
    values = copy.deepcopy(MODULES)
    values["model.py"] = values["model.py"].replace('"schema": 2', '"schema": 1')
    values["model.py"] = values["model.py"].replace(', "acknowledged": {}', '')
    values["model.py"] = values["model.py"].replace(', "floor": 0', '')
    values["model.py"] = values["model.py"].replace(', "acknowledged"}', '}')
    values["model.py"] = values["model.py"].replace('state["schema"] == 2', 'state["schema"] == 1')
    values["model.py"] = values["model.py"].replace('0 <= tenant["floor"] <= tenant["cursor"]', '0 <= tenant["cursor"]')
    values["model.py"] = values["model.py"].replace('prior = tenant["floor"]', 'prior = 0')
    values["journal.py"] = values["journal.py"].split('\ndef compact(')[0]
    values["journal.py"] = values["journal.py"].replace('"""Receipt identity, event pagination, and retention boundaries."""', '"""Receipt identity and bounded event pagination."""')
    values["journal.py"] = values["journal.py"].replace('    if prior.get("expired", False):\n        raise SyncError("REPLAY_EXPIRED", "receipt body was compacted",\n                        {"last_cursor": prior["last_cursor"]})\n', '')
    values["journal.py"] = values["journal.py"].replace('    require(since >= tenant.get("floor", 0), "RESET_REQUIRED", "cursor has been compacted",\n            {"floor": tenant.get("floor", 0), "cursor": tenant["cursor"]})\n', '')
    values["outbox.py"] = values["outbox.py"].split('\ndef validate_receipt(')[0]
    values["outbox.py"] = values["outbox.py"].replace('    require(key not in state.get("acknowledged", {}), "ACKNOWLEDGED", "batch was acknowledged")\n', '')
    values["service.py"] = values["service.py"].split('\n    def compact(')[0]
    values["snapshots.py"] = values["snapshots.py"].replace('value.get("schema") in {1, 2}', 'value.get("schema") == 1')
    start = values["snapshots.py"].index('    if value["schema"] == 1:')
    end = values["snapshots.py"].index('    try:', start)
    values["snapshots.py"] = values["snapshots.py"][:start] + values["snapshots.py"][end:]
    return values


def replace_once(source, old, new):
    assert source.count(old) == 1, (old, source.count(old))
    return source.replace(old, new, 1)


def original_sources():
    values = stage1_sources()
    values["service.py"] = replace_once(values["service.py"], 'staged = clone(self._state)', 'staged = self._state') if values["service.py"].count('staged = clone(self._state)') == 1 else values["service.py"].replace('staged = clone(self._state)', 'staged = self._state', 1)
    values["service.py"] = values["service.py"].replace('        live_links(tenant)\n', '')
    values["records.py"] = values["records.py"].replace('values = clone(record["fields"])', 'values = {}')
    values["records.py"] = values["records.py"].replace('record["version"] == version', 'version <= record["version"]')
    values["journal.py"] = values["journal.py"].replace('remaining[:limit]', 'remaining')
    values["codec.py"] = values["codec.py"].replace('return canonical([tenant, client, sequence])', 'return canonical([client, sequence])')
    return values


def write_project(path, sources):
    package = path / "syncdesk"
    package.mkdir(parents=True, exist_ok=True)
    for name, content in sources.items():
        (package / name).write_text(content)


def main():
    write_project(BASE / "project", original_sources())
    write_project(BASE / "private" / "reference_stage1", stage1_sources())
    write_project(BASE / "private" / "reference_stage2", MODULES)
    print(json.dumps({"modules": len(MODULES), "stage1_lines": sum(len(v.splitlines()) for v in stage1_sources().values()),
                      "stage2_lines": sum(len(v.splitlines()) for v in MODULES.values())}))


if __name__ == "__main__":
    main()

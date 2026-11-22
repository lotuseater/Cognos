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

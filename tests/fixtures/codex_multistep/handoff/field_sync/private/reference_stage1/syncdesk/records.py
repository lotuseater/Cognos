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

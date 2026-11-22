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

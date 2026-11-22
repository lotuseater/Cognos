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
        temporary.write_text(text + "\n", encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()

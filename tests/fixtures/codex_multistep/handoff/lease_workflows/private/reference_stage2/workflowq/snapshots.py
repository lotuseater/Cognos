"""Snapshot migration never invents a deadline for an existing worker."""
import json
from pathlib import Path

from .codec import clone, resources
from .errors import WorkflowError, require
from .graph import topological
from .model import empty_state, validate_state
from .resources import validate_usage


def load_snapshot(snapshot=None, capacity=None):
    if snapshot is None:
        return empty_state(resources({"cpu": 2, "gpu": 1} if capacity is None else capacity,
                                     "capacity", allow_zero=True))
    require(isinstance(snapshot, dict), "SNAPSHOT", "snapshot must be an object")
    value = clone(snapshot)
    require(value.get("schema") in {1, 2}, "SNAPSHOT", "unsupported snapshot schema")
    if value["schema"] == 1:
        value["schema"] = 2
        for workflow in value.get("workflows", {}).values():
            for job in workflow.get("jobs", {}).values():
                if job.get("active") is not None:
                    job["active"].setdefault("expires_at", None)
    if capacity is not None:
        require(capacity == value.get("capacity"), "SNAPSHOT", "cannot override restored capacity")
    try:
        resources(value["capacity"], "capacity", allow_zero=True)
        result = validate_state(value)
        for workflow in result["workflows"].values():
            topological(sorted(workflow["jobs"].values(), key=lambda job: job["order"]))
        validate_usage(result)
        return result
    except (KeyError, TypeError) as exc:
        raise WorkflowError("SNAPSHOT", "malformed snapshot") from exc


def dump_snapshot(state):
    return clone(state)


def read_file(path):
    try:
        return load_snapshot(json.loads(Path(path).read_text(encoding="utf-8")))
    except (ValueError, OSError) as exc:
        if isinstance(exc, WorkflowError):
            raise
        raise WorkflowError("SNAPSHOT", "cannot read snapshot") from exc


def write_file(path, state):
    destination = Path(path)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        temporary.write_text(json.dumps(state, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()

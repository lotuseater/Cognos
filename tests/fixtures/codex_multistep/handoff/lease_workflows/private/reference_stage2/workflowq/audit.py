"""Append-only audit events and strictly bounded pagination."""
from .codec import clone, integer
from .errors import require


def append(state, job, kind, now, details=None):
    event = {"sequence": len(state["events"]) + 1, "at": now,
             "workflow": job["workflow"], "job": job["id"],
             "type": kind, "attempt": job["attempts"], "details": clone(details or {})}
    state["events"].append(event)
    return clone(event)


def page(state, since=0, limit=100):
    integer(since, "since")
    integer(limit, "limit", 1)
    require(limit <= 1000, "INVALID", "event page exceeds 1000")
    require(since <= len(state["events"]), "CURSOR", "event cursor is ahead")
    remaining = state["events"][since:]
    events = remaining[:limit]
    return {"events": clone(events), "cursor": events[-1]["sequence"] if events else since,
            "has_more": len(events) < len(remaining)}


def counts(state):
    result = {}
    for event in state["events"]:
        key = event["type"]
        result[key] = result.get(key, 0) + 1
    return dict(sorted(result.items()))

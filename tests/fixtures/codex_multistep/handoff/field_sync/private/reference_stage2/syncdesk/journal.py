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

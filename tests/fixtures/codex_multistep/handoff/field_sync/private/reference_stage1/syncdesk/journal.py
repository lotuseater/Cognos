"""Receipt identity and bounded event pagination."""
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
    remaining = [event for event in tenant["events"] if event["cursor"] > since]
    page = remaining[:limit]
    return {"events": clone(page), "cursor": page[-1]["cursor"] if page else since,
            "has_more": len(remaining) > len(page)}


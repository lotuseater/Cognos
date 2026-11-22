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

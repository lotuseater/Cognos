"""A local queue is deliberately separate from committed server state."""
from .codec import clone, envelope, fingerprint, identity, server_id
from .errors import require


def enqueue(state, batch):
    batch = envelope(batch)
    key = identity(batch["tenant"], batch["client"], batch["sequence"])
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


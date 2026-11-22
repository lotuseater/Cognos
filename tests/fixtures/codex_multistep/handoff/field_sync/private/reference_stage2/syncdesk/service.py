"""Transaction boundary for public replication and local-queue operations."""
from . import journal, outbox
from .codec import client_key, clone, envelope, fingerprint, text
from .errors import require
from .model import live_links, projection, tenant_state
from .records import apply_operation, reserve_aliases
from .snapshots import dump_snapshot, load_snapshot


class SyncService:
    def __init__(self, snapshot=None):
        self._state = load_snapshot(snapshot)

    def snapshot(self):
        return dump_snapshot(self._state)

    def commit(self, batch):
        batch = envelope(batch)
        digest = fingerprint(batch)
        previous = journal.replay(self._state, batch, digest)
        if previous is not None:
            return previous
        sequence_key = client_key(batch["tenant"], batch["client"])
        require(batch["sequence"] == self._state["sequences"].get(sequence_key, 0) + 1,
                "SEQUENCE", "new batches must advance this client's sequence by one")
        staged = clone(self._state)
        tenant = tenant_state(staged, batch["tenant"], create=True)
        mapping = reserve_aliases(tenant, batch["operations"])
        changes = []
        for operation in batch["operations"]:
            record = apply_operation(tenant, operation, mapping)
            changes.append(journal.append_event(tenant, batch, record))
        live_links(tenant)
        staged["sequences"][sequence_key] = batch["sequence"]
        receipt = journal.save_receipt(staged, batch, digest, mapping, changes)
        self._state = staged
        return clone(receipt)

    def get_record(self, tenant, record, include_deleted=False):
        text(tenant, "tenant")
        value = tenant_state(self._state, tenant)["records"].get(record)
        if value is None or value["deleted"] and not include_deleted:
            return None
        return projection(value)

    def list_records(self, tenant, include_deleted=False):
        text(tenant, "tenant")
        records = tenant_state(self._state, tenant)["records"]
        return [projection(records[key]) for key in sorted(records)
                if include_deleted or not records[key]["deleted"]]

    def pull(self, tenant, since=0, limit=100):
        text(tenant, "tenant")
        return journal.pull(self._state, tenant, since, limit)

    def enqueue(self, batch):
        staged = clone(self._state)
        result = outbox.enqueue(staged, batch)
        self._state = staged
        return result

    def pending(self, tenant, client=None):
        text(tenant, "tenant")
        if client is not None:
            text(client, "client")
        return outbox.pending(self._state, tenant, client)

    def compact(self, tenant, through):
        text(tenant, "tenant")
        staged = clone(self._state)
        result = journal.compact(staged, tenant, through)
        self._state = staged
        return result

    def bootstrap(self, tenant):
        text(tenant, "tenant")
        data = tenant_state(self._state, tenant)
        return {"tenant": tenant, "cursor": data["cursor"], "floor": data["floor"],
                "records": self.list_records(tenant, include_deleted=True)}

    def acknowledge(self, receipt):
        staged = clone(self._state)
        result = outbox.acknowledge(staged, clone(receipt))
        self._state = staged
        return clone(result)

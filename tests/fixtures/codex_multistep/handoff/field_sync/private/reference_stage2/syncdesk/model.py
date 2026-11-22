"""State construction and invariants, independent of transport."""
from .codec import clone, server_id
from .errors import require


def empty_state():
    return {"schema": 2, "tenants": {}, "sequences": {}, "receipts": {},
            "outbox": {}, "acknowledged": {}}


def new_tenant():
    return {"next_id": 1, "cursor": 0, "floor": 0, "records": {}, "events": []}


def tenant_state(state, tenant, create=False):
    if tenant not in state["tenants"] and create:
        state["tenants"][tenant] = new_tenant()
    return state["tenants"].get(tenant, new_tenant())


def allocate(tenant):
    result = "r" + str(tenant["next_id"]).zfill(6)
    tenant["next_id"] += 1
    return result


def live_links(tenant):
    records = tenant["records"]
    for record in records.values():
        if record["deleted"]:
            continue
        for target in record["links"]:
            require(target != record["id"], "LINK", "self-links are forbidden")
            require(target in records and not records[target]["deleted"],
                    "LINK", "a live record must reference live records in its tenant")


def validate_state(state):
    require(isinstance(state, dict), "SNAPSHOT", "snapshot must be an object")
    required = {"schema", "tenants", "sequences", "receipts", "outbox", "acknowledged"}
    require(set(state) == required, "SNAPSHOT", "snapshot has unexpected or missing members")
    require(state["schema"] == 2, "SNAPSHOT", "unsupported snapshot schema")
    for name in required - {"schema"}:
        require(isinstance(state[name], dict), "SNAPSHOT", name + " must be an object")
    for tenant in state["tenants"].values():
        require(type(tenant["cursor"]) is int and 0 <= tenant["floor"] <= tenant["cursor"],
                "SNAPSHOT", "invalid cursor bounds")
        require(type(tenant["next_id"]) is int and tenant["next_id"] >= 1,
                "SNAPSHOT", "invalid allocator")
        prior = tenant["floor"]
        for event in tenant["events"]:
            require(event["cursor"] == prior + 1, "SNAPSHOT", "events are not contiguous")
            prior = event["cursor"]
        require(prior == tenant["cursor"], "SNAPSHOT", "journal does not reach cursor")
        for key, record in tenant["records"].items():
            require(key == record["id"] and server_id(key), "SNAPSHOT", "record identity mismatch")
            require(type(record["version"]) is int and record["version"] >= 1,
                    "SNAPSHOT", "invalid record version")
            require(type(record["deleted"]) is bool, "SNAPSHOT", "invalid deletion marker")
        live_links(tenant)
    return clone(state)


def projection(record):
    return clone({"id": record["id"], "version": record["version"],
                  "deleted": record["deleted"], "fields": record["fields"],
                  "links": record["links"]})

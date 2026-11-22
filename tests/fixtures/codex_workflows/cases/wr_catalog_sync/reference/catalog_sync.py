import copy
from catalog_rules import validate
from catalog_output import render
def sync_catalog(current, changes):
    validate(changes)
    state = copy.deepcopy(current)
    counts = dict(added=0, updated=0, removed=0)
    for change in changes:
        sku = change["sku"]
        if change["op"] == "remove":
            if sku in state:
                del state[sku]
                counts["removed"] += 1
        else:
            value = {k: change[k] for k in ("stock", "price_cents")}
            if sku not in state:
                counts["added"] += 1
            elif state[sku] != value:
                counts["updated"] += 1
            state[sku] = value
    return render(state, counts)

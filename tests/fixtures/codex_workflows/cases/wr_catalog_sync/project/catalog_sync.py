from catalog_rules import validate
from catalog_output import render
def sync_catalog(current, changes):
    validate(changes)
    for change in changes:
        if change["op"] == "put":
            current[change["sku"]] = {k:change[k] for k in ("stock","price_cents")}
    return render(current,dict(added=0,updated=0,removed=0))

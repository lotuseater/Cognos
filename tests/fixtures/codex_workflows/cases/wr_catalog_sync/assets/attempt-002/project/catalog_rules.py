def validate(changes):
    for change in changes:
        if change.get("op") not in ("put", "remove"):
            raise ValueError("unknown operation")
        if not isinstance(change.get("sku"), str) or not change["sku"]:
            raise ValueError("sku is required")
        if change["op"] == "put":
            for key in ("stock", "price_cents"):
                if type(change.get(key)) is not int or change[key] < 0:
                    raise ValueError("stock and price_cents must be nonnegative integers")

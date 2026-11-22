def total_order(order, tax_bps):
    subtotal = sum(item["price_cents"] * item["quantity"] for item in order["items"])
    tax = round(subtotal * tax_bps / 10000)
    return subtotal, tax, subtotal + tax

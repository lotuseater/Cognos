def total_order(order, tax_bps):
    subtotal = sum(item["price_cents"] * item["quantity"] for item in order["items"])
    magnitude = (abs(subtotal) * tax_bps + 5000) // 10000
    tax = -magnitude if subtotal < 0 else magnitude
    return subtotal, tax, subtotal + tax

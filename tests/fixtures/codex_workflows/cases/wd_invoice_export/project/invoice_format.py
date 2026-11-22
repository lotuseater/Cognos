def encode(rows):
    header = "order_id,customer,subtotal_cents,tax_cents,total_cents\n"
    return header + "".join(",".join(map(str,row)) + "\n" for row in rows)

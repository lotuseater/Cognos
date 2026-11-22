from invoice_math import total_order
from invoice_format import encode
def export_csv(orders, tax_bps):
    if type(tax_bps) is not int or not 0 <= tax_bps <= 10000:
        raise ValueError("tax_bps must be an integer from 0 through 10000")
    return encode([[o["id"], o["customer"], *total_order(o, tax_bps)]
                   for o in sorted(orders,key=lambda item:item["id"])])

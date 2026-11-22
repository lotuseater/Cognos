import csv
import io
def encode(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["order_id", "customer", "subtotal_cents", "tax_cents", "total_cents"])
    writer.writerows(rows)
    return stream.getvalue()

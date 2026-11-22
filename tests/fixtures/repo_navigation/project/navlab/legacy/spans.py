"""Old floating point viewport spans; unrelated to integer packet windows."""
def decode_span(packet):
    return tuple(float(x) for x in packet.split(","))

def span_row(left, stop):
    return [left, stop]

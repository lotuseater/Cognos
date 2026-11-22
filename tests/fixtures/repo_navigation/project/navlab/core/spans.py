from navlab.core.wire import ascii_integer

def decode_span(packet):
    """Read inclusive 'left:right' packets into half-open (left, right+1), or None."""
    if not isinstance(packet, str) or packet.count(":") != 1:
        return None
    left, right = (ascii_integer(part) for part in packet.split(":"))
    if left is None or right is None or right < left:
        return None
    return (left, right + 1)

def span_row(left, stop):
    """Expose a half-open interval as start plus count, not end coordinates."""
    return {"start": left, "count": stop - left}

def take_frame(buffer):
    """Return (payload bytes, remaining bytes), or None if incomplete.

    A frame has a two-byte unsigned big-endian length followed by exactly
    that many payload bytes. A zero-length payload is a complete frame.
    """
    if len(buffer) < 2:
        return None
    size = int.from_bytes(buffer[:2], 'big')
    if len(buffer) < 2 + size:
        return None
    return buffer[2:2 + size], buffer[2 + size:]

def frame_batch(payloads, tail):
    """Frames are exposed as lowercase hex strings; pending data stays bytes."""
    return {'frames': [payload.hex() for payload in payloads], 'pending': tail}

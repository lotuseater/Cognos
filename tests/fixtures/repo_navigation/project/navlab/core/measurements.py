from navlab.core.wire import split_record, ascii_integer

def decode_measurement(raw):
    """Read sensor|signed-integer; return (sensor, value), or None."""
    parts = split_record(raw)
    if parts is None or len(parts) != 2 or not parts[0]:
        return None
    value = ascii_integer(parts[1])
    return None if value is None else (parts[0], value)

def bucket_row(sensor, lower, count):
    """The public record uses a nested half-open bucket start and frequency."""
    return {"sensor": sensor, "bucket": {"lower": lower, "n": count}}

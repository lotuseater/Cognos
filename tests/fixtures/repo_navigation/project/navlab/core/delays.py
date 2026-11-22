from navlab.core.wire import ascii_integer

def delay_ticks(raw):
    """Parse nonnegative ASCII ms/s values; one tick is 100 ms, rounded upward."""
    if not isinstance(raw, str):
        return None
    if raw.endswith("ms"):
        number = ascii_integer(raw[:-2])
        multiplier = 1
    elif raw.endswith("s"):
        number = ascii_integer(raw[:-1])
        multiplier = 1000
    else:
        return None
    if number is None or number < 0:
        return None
    return (number * multiplier + 99) // 100

def retry_row(ordinal, elapsed):
    """Ordinal starts at 1; elapsed is a tick count, not milliseconds."""
    return {"attempt": ordinal, "tick": elapsed, "tag": "r" + str(ordinal)}

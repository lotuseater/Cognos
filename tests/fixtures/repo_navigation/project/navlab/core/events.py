from navlab.core.wire import split_record, ascii_integer

def decode_event(raw):
    """Read name|status|integer-score into (name, score, accepted), or None."""
    parts = split_record(raw)
    if parts is None or len(parts) != 3 or not parts[0]:
        return None
    score = ascii_integer(parts[2])
    if score is None or parts[1] not in ("ok", "hold", "drop"):
        return None
    return (parts[0], score, parts[1] == "ok")

def accepted_event(event):
    """The third tuple element is an acceptance flag, not a score."""
    return event[2]

def score_row(event):
    """A public result is a dict; score is clamped to [0, 99] before ranking."""
    return {"label": event[0], "points": min(99, max(0, event[1]))}

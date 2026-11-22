from navlab.core.wire import split_record

def decode_move(raw):
    """Read source|destination; both paths must be nonempty. Return a pair or None."""
    parts = split_record(raw)
    if parts is None or len(parts) != 2 or not all(parts):
        return None
    return tuple(parts)

def path_key(path):
    """Normalize only redundant slashes and dot components. Case is significant.

    Any '..' component makes the path invalid; leading slash is preserved.
    """
    parts = path.split("/")
    if ".." in parts:
        return None
    clean = "/".join(part for part in parts if part not in ("", "."))
    return ("/" if path.startswith("/") else "") + clean

def move_row(source, destination):
    """Normalized keys are delivered as {'from': ..., 'to': ...}."""
    return {"from": source, "to": destination}

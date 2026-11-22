from navlab.core.wire import split_record, ascii_integer

def revision_key(text):
    """Exactly two nonnegative ASCII integer components, compared numerically."""
    if not isinstance(text, str) or text.count(".") != 1:
        return None
    parts = tuple(ascii_integer(part) for part in text.split("."))
    return None if any(part is None or part < 0 for part in parts) else parts

def decode_manifest(raw):
    """Read name|major.minor|payload; return a dict with numeric rev, or None."""
    parts = split_record(raw)
    if parts is None or len(parts) != 3 or not parts[0]:
        return None
    revision = revision_key(parts[1])
    if revision is None:
        return None
    return {"name": parts[0], "rev": revision, "data": parts[2]}

def manifest_row(item):
    """Canonical versions discard leading zeros; body is the payload field."""
    major, minor = item["rev"]
    return {"name": item["name"], "version": f"{major}.{minor}", "body": item["data"]}

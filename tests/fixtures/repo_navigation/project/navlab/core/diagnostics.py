from navlab.core.wire import split_record, ascii_integer

def decode_diagnostic(raw):
    """Read path|line|severity|message; line >=1 and severity is error/warning/info."""
    parts = split_record(raw)
    if parts is None or len(parts) != 4 or not parts[0]:
        return None
    line = ascii_integer(parts[1])
    rank = {"error": 0, "warning": 1, "info": 2}.get(parts[2])
    if line is None or line < 1 or rank is None:
        return None
    return (parts[0], line, rank, parts[3])

def diagnostic_key(item):
    """Identity ignores message spelling: path, line, severity rank."""
    return item[:3]

def diagnostic_row(item):
    """The displayed message is at most 24 characters; the row is a 4-tuple."""
    return (item[0], item[1], ("E", "W", "I")[item[2]], item[3][:24])

from navlab.core.wire import split_record, ascii_integer

def decode_notice(raw):
    """Read channel|sequence|body; channel is nonempty and sequence is nonnegative."""
    parts = split_record(raw)
    if parts is None or len(parts) != 3 or not parts[0]:
        return None
    sequence = ascii_integer(parts[1])
    if sequence is None or sequence < 0:
        return None
    return {"stream": parts[0], "seq": sequence, "text": parts[2]}

def notice_row(notice):
    """The output is a 3-tuple (channel, sequence, body), not a source dict."""
    return (notice["stream"], notice["seq"], notice["text"])

"""Deprecated v0 event API: do not mix this format with navlab.core.events."""
def decode_event(raw):
    """Old wire data is comma-delimited and returns a dict."""
    name, value = raw.split(",")
    return {"name": name, "score": float(value)}

def score_row(event):
    return (event["name"].lower(), event["score"])

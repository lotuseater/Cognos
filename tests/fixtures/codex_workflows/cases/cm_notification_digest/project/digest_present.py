def present(recipient, events, limit):
    return {"recipient":recipient,"items":events[:limit],"omitted":0}

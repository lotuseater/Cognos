from delivery_transport import send_one
def deliver(events, sender, max_attempts=3):
    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")
    if any(not isinstance(e.get("id"), str) or not e["id"] for e in events):
        raise ValueError("event id must be a nonempty string")
    seen, results = set(), []
    for event in events:
        if event["id"] not in seen:
            seen.add(event["id"])
            results.append(send_one(event, sender, max_attempts))
    return results

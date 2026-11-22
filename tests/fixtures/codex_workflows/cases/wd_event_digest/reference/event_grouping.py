def first_events(events):
    seen = set()
    for event in events:
        if event["id"] not in seen:
            seen.add(event["id"])
            yield event
def aggregate(events):
    groups = {}
    for event in events:
        key = event["service"]
        row = groups.setdefault(key, {"service": key, "count": 0, "last_message": ""})
        row["count"] += 1
        row["last_message"] = event["message"]
    return [groups[key] for key in sorted(groups)]

def first_events(events):
    return {event["id"]: event for event in events}.values()
def aggregate(events):
    groups = {}
    for event in events:
        key = event["service"]
        row = groups.setdefault(key, {"service": key, "count": 0, "last_message": ""})
        row["count"] += 1
        row["last_message"] = event["message"]
    return list(groups.values())

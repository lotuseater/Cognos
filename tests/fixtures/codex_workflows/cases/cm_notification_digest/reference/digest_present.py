from digest_preferences import LEVEL
def present(recipient, events, limit):
    ordered = sorted(events, key=lambda event: -LEVEL[event["severity"]])
    return {"recipient": recipient,
            "items": [{"id": e["id"], "subject": e["subject"]} for e in ordered[:limit]],
            "omitted": max(0, len(ordered) - limit)}

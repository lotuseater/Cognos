from digest_preferences import settings, LEVEL
from digest_present import present
def build_digest(events, preferences):
    seen, grouped = set(), {}
    for event in events:
        recipient = event["recipient"]
        key = (recipient, event["id"])
        if key in seen:
            continue
        seen.add(key)
        enabled, threshold, limit = settings(preferences, recipient)
        if enabled and event["channel"] == "email" and event["unread"] is True and LEVEL[event["severity"]] >= threshold:
            grouped.setdefault(recipient, []).append(event)
    return [present(recipient, grouped[recipient], settings(preferences, recipient)[2])
            for recipient in sorted(grouped)]

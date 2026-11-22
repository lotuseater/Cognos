from digest_preferences import settings
from digest_present import present
def build_digest(events, preferences):
    grouped={}
    for event in events:
        if event["unread"]:
            grouped.setdefault(event["recipient"],[]).append(event)
    return [present(recipient,values,settings(preferences,recipient)[2]) for recipient,values in grouped.items()]

def parse_event(event):
    if not isinstance(event,dict):raise ValueError("invalid_event")
    for key in ("id","tenant"):
        if not isinstance(event.get(key),str) or not event[key]:raise ValueError("invalid_event")
    if event.get("kind") not in ("charge","refund") or type(event.get("amount")) is not int or not 1<=event["amount"]<=1000000 or type(event.get("time")) is not int or event["time"]<0:raise ValueError("invalid_event")
    if event["kind"]=="refund" and (not isinstance(event.get("ref"),str) or not event["ref"]):raise ValueError("invalid_event")
    return dict(event)

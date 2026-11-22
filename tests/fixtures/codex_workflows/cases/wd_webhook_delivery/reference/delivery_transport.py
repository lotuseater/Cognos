import copy
from delivery_policy import classify
def send_one(event, sender, limit):
    for attempt in range(1, limit + 1):
        try:
            code = sender(copy.deepcopy(event), attempt)
            decision = classify(code)
        except TimeoutError:
            code, decision = None, "retry"
        if decision != "retry":
            return dict(id=event["id"],status=decision,attempts=attempt,http_status=code)
    return dict(id=event["id"],status="exhausted",attempts=limit,http_status=code)

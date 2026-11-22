import re
def selected(events, month):
    if not isinstance(month,str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",month):
        raise ValueError("month must be YYYY-MM")
    seen = set()
    for event in events:
        key=(event["account"],event["id"])
        if event["month"] == month and key not in seen:
            seen.add(key)
            yield event

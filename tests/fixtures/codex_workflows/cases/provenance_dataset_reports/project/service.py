from domain import parse_event
def run(payload):
    start=payload.get("start",0);end=payload.get("end",1000000);totals={};rejected=[];accepted=0
    for index,raw in enumerate(payload.get("events",[])):
        try:event=parse_event(raw)
        except (ValueError,TypeError,KeyError):rejected.append([index,"invalid_event"]);continue
        accepted+=1
        if start<=event["time"]<end:
            delta=event["amount"] if event["kind"]=="charge" else -event["amount"]
            totals[event["tenant"]]=totals.get(event["tenant"],0)+delta
    return {"totals":[{"tenant":k,"cents":v} for k,v in sorted(totals.items())],"accepted":accepted,"rejected":rejected}

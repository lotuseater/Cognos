from domain import parse_event
def run(payload):
    start=payload.get("start",0);end=payload.get("end",1000000)
    seen={};charges={};totals={};rejected=[];accepted=0
    for index,raw in enumerate(payload.get("events",[])):
        try:event=parse_event(raw)
        except (ValueError,TypeError,KeyError):rejected.append([index,"invalid_event"]);continue
        key=event["id"]
        if key in seen:
            if seen[key]!=event:rejected.append([index,"conflict"])
            continue
        if event["kind"]=="refund":
            origin=charges.get(event["ref"])
            if origin is None:rejected.append([index,"unknown_reference"]);continue
            if origin["tenant"]!=event["tenant"]:rejected.append([index,"tenant_mismatch"]);continue
            if event["amount"]>origin["remaining"]:rejected.append([index,"over_refund"]);continue
            origin["remaining"]-=event["amount"]
        else:charges[key]={"tenant":event["tenant"],"remaining":event["amount"]}
        seen[key]=event;accepted+=1
        if start<=event["time"]<end:
            delta=event["amount"] if event["kind"]=="charge" else -event["amount"]
            totals[event["tenant"]]=totals.get(event["tenant"],0)+delta
    return {"totals":[{"tenant":k,"cents":v} for k,v in sorted(totals.items())],"accepted":accepted,"rejected":rejected}

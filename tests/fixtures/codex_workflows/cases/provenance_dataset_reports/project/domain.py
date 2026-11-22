def parse_event(event):
    out=dict(event);out["amount"]=int(out["amount"]);return out

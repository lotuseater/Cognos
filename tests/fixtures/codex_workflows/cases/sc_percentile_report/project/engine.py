def run_query(payload):
    request=payload.get("request",{})
    percentile=request.get("percentile",50)
    minimum=request.get("minimum")
    if type(percentile) not in (int,float) or percentile not in (25,50,75,100):
        raise ValueError("invalid percentile")
    percentile=int(percentile)
    if minimum is not None and (type(minimum) not in (int,float) or (type(minimum) is float and not minimum.is_integer())):
        raise ValueError("invalid minimum")
    groups={}
    for row in payload["rows"]:
        value=row["value"]
        if minimum is not None and (value is None or value < minimum):
            continue
        values=groups.setdefault(row["group"],[])
        if value is not None:
            values.append(value)
    result=[]
    for name in sorted(groups):
        values=sorted(groups[name])
        rank=(len(values)*percentile+99)//100
        result.append(dict(key=name,count=len(values),value=(values[(len(values)-1)//2]+values[len(values)//2])/2 if values else None))
    return {"groups":result}
